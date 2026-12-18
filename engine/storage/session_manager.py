
import json
import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4


SESSION_ROOT = Path(tempfile.gettempdir()) / "SemantiDB" / "sessions"
SESSION_TIMEOUT = timedelta(hours=24)


class DatasetSessionManager:
    def __init__(self, storage_dir: Path | None = None):
        self.storage_dir = Path(storage_dir) if storage_dir else SESSION_ROOT
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _now():
        return datetime.now(timezone.utc)

    def _session_dir(self, dataset_id: str) -> Path:
        try:
            safe_id = str(UUID(dataset_id))
        except (ValueError, TypeError, AttributeError):
            raise ValueError("Invalid dataset ID.")

        return self.storage_dir / safe_id

    def _metadata_path(self, session_dir: Path) -> Path:
        return session_dir / "metadata.json"

    def create_session(self, filename: str, content: bytes) -> dict:
        extension = Path(filename).suffix.lower()

        if extension not in {".csv", ".xlsx", ".xlsm"}:
            raise ValueError("Unsupported file extension.")

        if not content:
            raise ValueError("Cannot store an empty file.")

        dataset_id = str(uuid4())
        session_dir = self._session_dir(dataset_id)
        session_dir.mkdir(parents=True)

        now = self._now()
        original_path = session_dir / f"original{extension}"

        try:
            original_path.write_bytes(content)

            metadata = {
                "dataset_id": dataset_id,
                "original_filename": Path(filename).name,
                "file_extension": extension,
                "created_at": now.isoformat(),
                "last_accessed_at": now.isoformat(),
            }

            self._metadata_path(session_dir).write_text(
                json.dumps(metadata, indent=2),
                encoding="utf-8",
            )

            return {
                **metadata,
                "original_path": original_path,
            }

        except Exception:
            shutil.rmtree(session_dir, ignore_errors=True)
            raise

    def get_session(self, dataset_id: str) -> dict:
        session_dir = self._session_dir(dataset_id)
        metadata_path = self._metadata_path(session_dir)

        if not metadata_path.is_file():
            raise FileNotFoundError("Dataset session not found.")

        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))

        last_accessed = datetime.fromisoformat(
            metadata["last_accessed_at"]
        )

        if self._now() - last_accessed >= SESSION_TIMEOUT:
            self.close_session(dataset_id)
            raise FileNotFoundError("Dataset session has expired.")

        metadata["last_accessed_at"] = self._now().isoformat()

        metadata_path.write_text(
            json.dumps(metadata, indent=2),
            encoding="utf-8",
        )

        original_path = session_dir / f"original{metadata['file_extension']}"

        if not original_path.is_file():
            raise FileNotFoundError("Original dataset file not found.")

        return {
            **metadata,
            "original_path": original_path,
        }


    def save_profile_metadata(
        self,
        dataset_id: str,
        profiles: list[dict],
    ) -> None:
        """Save JSON-serializable profiling results in session metadata."""

        # Validate the session and refresh its inactivity timer.
        self.get_session(dataset_id)

        session_dir = self._session_dir(dataset_id)
        metadata_path = self._metadata_path(session_dir)

        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )

        # Validate that profiles can be safely stored as JSON.
        json.dumps(profiles)

        metadata["profiles"] = profiles
        metadata["last_accessed_at"] = self._now().isoformat()

        temporary_path = session_dir / "metadata.tmp"

        try:
            temporary_path.write_text(
                json.dumps(metadata, indent=2),
                encoding="utf-8",
            )
            temporary_path.replace(metadata_path)
        finally:
            temporary_path.unlink(missing_ok=True)

    def close_session(self, dataset_id: str) -> bool:
        session_dir = self._session_dir(dataset_id)

        if not session_dir.exists():
            return False

        shutil.rmtree(session_dir)
        return True

    def cleanup_expired_sessions(self) -> int:
        removed = 0
        now = self._now()

        for session_dir in self.storage_dir.iterdir():
            if not session_dir.is_dir():
                continue

            try:
                metadata_path = self._metadata_path(session_dir)

                if not metadata_path.is_file():
                    shutil.rmtree(session_dir)
                    removed += 1
                    continue

                metadata = json.loads(
                    metadata_path.read_text(encoding="utf-8")
                )

                last_accessed = datetime.fromisoformat(
                    metadata["last_accessed_at"]
                )

                if now - last_accessed >= SESSION_TIMEOUT:
                    shutil.rmtree(session_dir)
                    removed += 1

            except (ValueError, KeyError, json.JSONDecodeError, OSError):
                # Remove incomplete or unreadable session directories.
                shutil.rmtree(session_dir, ignore_errors=True)
                removed += 1

        return removed
