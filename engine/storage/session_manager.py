
import json
import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4
import hashlib
from datetime import date, time
from decimal import Decimal
from copy import deepcopy

from engine.cleaning.history_manager import initialize_history

SESSION_ROOT = Path(tempfile.gettempdir()) / "SemantiDB" / "sessions"
SESSION_TIMEOUT = timedelta(hours=24)

def _encode_value(value):
    """Convert supported Excel/Python values into JSON-safe values."""

    if isinstance(value, datetime):
        return {
            "__semantidb_type__": "datetime",
            "value": value.isoformat(),
        }

    if isinstance(value, date):
        return {
            "__semantidb_type__": "date",
            "value": value.isoformat(),
        }

    if isinstance(value, time):
        return {
            "__semantidb_type__": "time",
            "value": value.isoformat(),
        }

    if isinstance(value, Decimal):
        return {
            "__semantidb_type__": "decimal",
            "value": str(value),
        }

    if isinstance(value, timedelta):
        return {
            "__semantidb_type__": "timedelta",
            "value": value.total_seconds(),
        }

    if isinstance(value, dict):
        return {
            key: _encode_value(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [_encode_value(item) for item in value]

    return value


def _decode_value(value):
    """Restore supported Python values from JSON."""

    if isinstance(value, dict):
        value_type = value.get("__semantidb_type__")

        if value_type == "datetime":
            return datetime.fromisoformat(value["value"])

        if value_type == "date":
            return date.fromisoformat(value["value"])

        if value_type == "time":
            return time.fromisoformat(value["value"])

        if value_type == "decimal":
            return Decimal(value["value"])

        if value_type == "timedelta":
            return timedelta(seconds=value["value"])

        return {
            key: _decode_value(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [_decode_value(item) for item in value]

    return value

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

        self.get_session(dataset_id)

        session_dir = self._session_dir(dataset_id)
        metadata_path = self._metadata_path(session_dir)

        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )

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

    def _selection_id(self, selection: dict) -> str:
        """Generate a deterministic ID for a selected table."""

        required_keys = {
            "sheet_name",
            "header_row",
            "column_indexes",
        }

        if not isinstance(selection, dict):
            raise ValueError("Invalid table selection.")

        if not required_keys.issubset(selection):
            raise ValueError("Incomplete table selection.")

        if (
            not isinstance(selection["sheet_name"], str)
            or not selection["sheet_name"].strip()
        ):
            raise ValueError("Invalid sheet name.")

        if (
            not isinstance(selection["header_row"], int)
            or isinstance(selection["header_row"], bool)
            or selection["header_row"] < 1
        ):
            raise ValueError("Invalid header row.")

        if (
            not isinstance(selection["column_indexes"], list)
            or not selection["column_indexes"]
            or any(
                not isinstance(index, int)
                or isinstance(index, bool)
                or index < 0
                for index in selection["column_indexes"]
            )
        ):
            raise ValueError("Invalid column selection.")

        if len(set(selection["column_indexes"])) != len(
            selection["column_indexes"]
        ):
            raise ValueError("Duplicate column indexes are not allowed.")

        normalized = {
            "sheet_name": selection["sheet_name"],
            "header_row": selection["header_row"],
            "column_indexes": selection["column_indexes"],
        }

        encoded = json.dumps(
            normalized,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

        return hashlib.sha256(encoded).hexdigest()

    def _working_state_path(
        self,
        dataset_id: str,
        selection: dict,
    ) -> Path:
        """Build the storage path for a selected table's working state."""

        session_dir = self._session_dir(dataset_id)
        selection_id = self._selection_id(selection)

        return (
            session_dir
            / "working"
            / selection_id
            / "state.json"
        )

    def get_working_state(
        self,
        dataset_id: str,
        selection: dict,
    ) -> dict | None:
        """Retrieve an existing working state, if available."""

        self.get_session(dataset_id)

        state_path = self._working_state_path(
            dataset_id,
            selection,
        )

        if not state_path.is_file():
            return None

        try:
            stored = json.loads(
                state_path.read_text(encoding="utf-8")
            )

            return _decode_value(stored)

        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise ValueError(
                "Working dataset state is corrupted."
            ) from error

    def save_working_state(
        self,
        dataset_id: str,
        selection: dict,
        state: dict,
    ) -> None:
        """Persist working data atomically."""

        self.get_session(dataset_id)

        if not isinstance(state, dict):
            raise ValueError("Working state must be a dictionary.")

        if not isinstance(state.get("rows"), list):
            raise ValueError("Working state rows must be a list.")

        if not isinstance(state.get("source_row_numbers"), list):
            raise ValueError(
                "Source row numbers must be provided as a list."
            )

        if len(state["rows"]) != len(state["source_row_numbers"]):
            raise ValueError(
                "Rows and source row numbers must have equal lengths."
            )

        if (
            not isinstance(state.get("version"), int)
            or isinstance(state.get("version"), bool)
            or state["version"] < 0
        ):
            raise ValueError("Invalid working state version.")

        state_path = self._working_state_path(
            dataset_id,
            selection,
        )

        state_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temporary_path = state_path.with_suffix(".tmp")

        try:
            encoded = _encode_value(state)

            temporary_path.write_text(
                json.dumps(encoded, indent=2, allow_nan=False),
                encoding="utf-8",
            )

            temporary_path.replace(state_path)

        finally:
            temporary_path.unlink(missing_ok=True)

    def get_or_create_working_state(
    self,
    dataset_id: str,
    selection: dict,
    initial_rows: list,
    source_row_numbers: list,
) -> dict:
        """
        Retrieve the existing working state or initialize it
        from the originally selected table.
        """
        existing_state = self.get_working_state(
            dataset_id,
            selection,
        )

        if existing_state is not None:
            if "history" not in existing_state:
                existing_state["history"] = initialize_history()

                self.save_working_state(
                    dataset_id,
                    selection,
                    existing_state,
                )

            return existing_state

        if not isinstance(initial_rows, list):
            raise ValueError("Initial rows must be a list.")

        if not isinstance(source_row_numbers, list):
            raise ValueError("Source row numbers must be a list.")

        if len(initial_rows) != len(source_row_numbers):
            raise ValueError(
                "Rows and source row numbers must have equal lengths."
            )

        state = {
            "dataset_id": dataset_id,
            "selection": deepcopy(selection),
            "version": 0,
            "rows": deepcopy(initial_rows),
            "source_row_numbers": deepcopy(source_row_numbers),
            "history": initialize_history(),
        }

        self.save_working_state(
            dataset_id,
            selection,
            state,
        )

        return deepcopy(state)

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
