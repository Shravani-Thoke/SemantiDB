
from datetime import date, datetime, time, timedelta,timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from threading import RLock
import json
import os
import re
from copy import deepcopy
import duckdb
from engine.semantic.schema_mapper import calculate_schema_fingerprint

def get_database_directory() -> Path:
    """Return the permanent local application-data directory."""
    local_app_data = os.environ.get("LOCALAPPDATA")

    if local_app_data:
        root = Path(local_app_data)
    else:
        root = Path.home() / ".local" / "share"

    directory = root / "SemantiDB" / "data"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


class DuckDBManager:
    """Manage persistent local analytical storage."""

    def __init__(self, database_path: Path | None = None):
        self.database_path = (
            Path(database_path)
            if database_path
            else get_database_directory() / "semantidb.duckdb"
        )

        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()

    @staticmethod
    def _validate_identifier(identifier: str) -> str:
        if not isinstance(identifier, str):
            raise ValueError("Identifier must be a string.")

        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", identifier):
            raise ValueError("Invalid SQL identifier.")

        return identifier

    @staticmethod
    def _quote_identifier(identifier: str) -> str:
        return '"' + identifier.replace('"', '""') + '"'

    def _connect(self, read_only: bool = False):
        return duckdb.connect(
            str(self.database_path),
            read_only=read_only,
        )
   
    @staticmethod
    def _infer_column_type(values: list) -> str:
        """Infer a DuckDB type from non-null values in one column."""

        values = [value for value in values if value is not None]

        if not values:
            return "VARCHAR"

        # Boolean must be checked separately because bool is a subclass of int.
        if all(isinstance(value, bool) for value in values):
            return "BOOLEAN"

        # Handle actual numeric Python values.
        if all(
            isinstance(value, (int, float, Decimal))
            and not isinstance(value, bool)
            for value in values
        ):
            if any(isinstance(value, float) for value in values):
                return "DOUBLE"

            if any(isinstance(value, Decimal) for value in values):
                decimals = [
                    value if isinstance(value, Decimal) else Decimal(value)
                    for value in values
                ]

                scale = max(
                    max(-value.as_tuple().exponent, 0)
                    for value in decimals
                )

                integer_digits = max(
                    max(value.adjusted() + 1, 1)
                    for value in decimals
                    if value != 0
                ) if any(value != 0 for value in decimals) else 1

                precision = integer_digits + scale

                if precision <= 38:
                    return f"DECIMAL({max(precision, 1)}, {scale})"

                return "DOUBLE"

            return "BIGINT"

        # Try to infer numeric types from strings and numeric values together.
        if all(
            isinstance(value, (str, int, float, Decimal))
            and not isinstance(value, bool)
            for value in values
        ):
            string_values = [
                value.strip()
                for value in values
                if isinstance(value, str)
            ]

            # Do not convert identifiers such as "00125" into 125.
            has_leading_zero_identifier = any(
                len(value) > 1
                and value.startswith("0")
                and value.isdigit()
                for value in string_values
            )

            if not has_leading_zero_identifier:
                try:
                    numeric_values = [
                        Decimal(str(value).strip())
                        for value in values
                    ]

                    if all(value.is_finite() for value in numeric_values):
                        if all(value == value.to_integral_value()
                            for value in numeric_values):
                            return "BIGINT"

                        return "DOUBLE"

                except (InvalidOperation, ValueError):
                    pass

        # Infer ISO dates only when all values are strings.
        if all(isinstance(value, str) for value in values):
            try:
                parsed_dates = [
                    date.fromisoformat(value)
                    for value in values
                ]

                if all(
                    parsed.isoformat() == original
                    for parsed, original in zip(parsed_dates, values)
                ):
                    return "DATE"

            except ValueError:
                pass

        types = {type(value) for value in values}

        if types == {bytes}:
            return "BLOB"

        if types == {datetime}:
            return "TIMESTAMP"

        if types == {date}:
            return "DATE"

        if types == {time}:
            return "TIME"

        if types == {timedelta}:
            return "INTERVAL"

        if types.issubset({date, datetime}):
            return "TIMESTAMP"

        return "VARCHAR"

    
    @staticmethod
    def _normalize_value(value, column_type: str):
        if value is None:
            return None

        if column_type == "VARCHAR":
            return str(value) if not isinstance(value, str) else value

        if column_type == "TIMESTAMP" and isinstance(value, date):
            if not isinstance(value, datetime):
                return datetime.combine(value, time.min)

        if column_type == "DOUBLE":
            return float(value)

        if column_type == "BIGINT":
            return int(value)

        if column_type.startswith("DECIMAL"):
            return Decimal(str(value))

        if column_type == "DATE" and isinstance(value, str):
            return date.fromisoformat(value)

        return value

    def load_dataset(
        self,
        table_name: str,
        columns: list[str],
        rows: list[dict],
        dataset_id: str,
        working_version: int,
    ) -> dict:
        """Replace an analytical table with the supplied working copy."""

        table_name = self._validate_identifier(table_name)

        if not isinstance(columns, list) or not columns:
            raise ValueError("Columns must be a non-empty list.")

        if any(
            not isinstance(column, str) or not column.strip()
            for column in columns
        ):
            raise ValueError("Column names must be non-empty strings.")

        if len({column.casefold() for column in columns}) != len(columns):
            raise ValueError("Column names must be unique.")

        if not isinstance(rows, list):
            raise ValueError("Rows must be a list.")

        if any(not isinstance(row, dict) for row in rows):
            raise ValueError("Every row must be a dictionary.")

        expected_columns = set(columns)

        for row in rows:
            if set(row.keys()) != expected_columns:
                raise ValueError(
                    "Every row must contain exactly the selected columns."
                )

        if (
            isinstance(working_version, bool)
            or not isinstance(working_version, int)
            or working_version < 0
        ):
            raise ValueError("Invalid working version.")

        if not isinstance(dataset_id, str) or not dataset_id.strip():
            raise ValueError("Invalid dataset ID.")

        column_types = {
            column: self._infer_column_type(
                [row[column] for row in rows]
            )
            for column in columns
        }

        normalized_rows = [
            [
                self._normalize_value(row[column], column_types[column])
                for column in columns
            ]
            for row in rows
        ]

        quoted_columns = [
            self._quote_identifier(column) for column in columns
        ]

        staging_name = f"_staging_{table_name}"
        quoted_staging = self._quote_identifier(staging_name)
        quoted_table = self._quote_identifier(table_name)

        column_definitions = ", ".join(
            f"{self._quote_identifier(column)} {column_types[column]}"
            for column in columns
        )

        with self._lock:
            connection = self._connect()
            transaction_started = False

            try:
                connection.execute("BEGIN TRANSACTION")
                transaction_started = True

                connection.execute(
                    f"DROP TABLE IF EXISTS {quoted_staging}"
                )

                connection.execute(
                    f"CREATE TABLE {quoted_staging} ({column_definitions})"
                )

                if normalized_rows:
                    placeholders = ", ".join(["?"] * len(columns))

                    connection.executemany(
                        f"INSERT INTO {quoted_staging} "
                        f"({', '.join(quoted_columns)}) "
                        f"VALUES ({placeholders})",
                        normalized_rows,
                    )

                connection.execute(
                    f"DROP TABLE IF EXISTS {quoted_table}"
                )

                connection.execute(
                    f"ALTER TABLE {quoted_staging} "
                    f"RENAME TO {quoted_table}"
                )

                connection.execute("""
                    CREATE TABLE IF NOT EXISTS _semantidb_metadata (
                        table_name VARCHAR PRIMARY KEY,
                        dataset_id VARCHAR NOT NULL,
                        working_version BIGINT NOT NULL,
                        row_count BIGINT NOT NULL,
                        column_names JSON NOT NULL
                    )
                """)

                connection.execute(
                    """
                    INSERT OR REPLACE INTO _semantidb_metadata
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        table_name,
                        dataset_id,
                        working_version,
                        len(rows),
                        json.dumps(columns),
                    ],
                )

                connection.execute("COMMIT")
                transaction_started = False

                return {
                    "table_name": table_name,
                    "dataset_id": dataset_id,
                    "working_version": working_version,
                    "row_count": len(rows),
                    "columns": columns,
                    "column_types": column_types,
                }

            except Exception:
                if transaction_started:
                    try:
                        connection.execute("ROLLBACK")
                    except duckdb.Error:
                        pass
                raise

            finally:
                connection.close()

    def get_table_info(self, table_name: str) -> dict:
        table_name = self._validate_identifier(table_name)

        with self._lock:
            connection = self._connect()

            try:
                metadata_exists = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.tables
                    WHERE table_name = '_semantidb_metadata'
                    """
                ).fetchone()[0]

                if not metadata_exists:
                    raise ValueError("Analytical table not found.")

                result = connection.execute(
                    """
                    SELECT dataset_id, working_version,
                        row_count, column_names
                    FROM _semantidb_metadata
                    WHERE table_name = ?
                    """,
                    [table_name],
                ).fetchone()

                if result is None:
                    raise ValueError("Analytical table not found.")

                columns = (
                    json.loads(result[3])
                    if isinstance(result[3], str)
                    else result[3]
                )

                schema_rows = connection.execute(
                    """
                    SELECT column_name, data_type
                    FROM information_schema.columns
                    WHERE table_name = ?
                    ORDER BY ordinal_position
                    """,
                    [table_name],
                ).fetchall()

                column_types = {
                    column_name: data_type
                    for column_name, data_type in schema_rows
                }

                if len(column_types) != len(columns):
                    raise ValueError(
                        "Analytical table schema does not match metadata."
                    )

                return {
                    "table_name": table_name,
                    "dataset_id": result[0],
                    "working_version": result[1],
                    "row_count": result[2],
                    "columns": columns,
                    "column_types": column_types,
                }

            finally:
                connection.close()

    def query_read_only(self, sql: str) -> list[dict]:
        """Execute SQL using a read-only database connection."""

        if not isinstance(sql, str) or not sql.strip():
            raise ValueError("SQL query cannot be empty.")

        with self._lock:
            connection = self._connect(read_only=True)

            try:
                reader = connection.execute(sql)

                if not reader.description:
                    raise ValueError("Query did not return a result.")

                columns = [
                    item[0] for item in reader.description
                ]

                return [
                    dict(zip(columns, row))
                    for row in reader.fetchall()
                ]

            finally:
                connection.close()

    def _ensure_semantic_registry_table(self, connection) -> None:
        """Create the append-only semantic registry history table."""

        connection.execute("""
            CREATE TABLE IF NOT EXISTS _semantidb_semantic_registries (
                dataset_id VARCHAR NOT NULL,
                table_name VARCHAR NOT NULL,
                registry_version BIGINT NOT NULL,
                working_version BIGINT NOT NULL,
                schema_fingerprint VARCHAR NOT NULL,
                registry_json JSON NOT NULL,
                approved_at TIMESTAMP NOT NULL,
                PRIMARY KEY (dataset_id, table_name, registry_version)
            )
        """)

    def save_approved_semantic_registry(self, registry) -> dict:
        """
        Persist an explicitly approved semantic registry.

        Each approval creates a new immutable version.
        Representative/category values are never persisted.

        Dataset identity, working version and schema fingerprint
        are validated inside the same transaction as the insert.
        """

        if hasattr(registry, "model_dump"):
            registry_data = registry.model_dump(mode="json")
        elif isinstance(registry, dict):
            registry_data = deepcopy(registry)
        else:
            raise ValueError("Registry must be a dictionary or Pydantic model.")

        identity = registry_data.get("identity")
        columns = registry_data.get("columns")

        if not isinstance(identity, dict):
            raise ValueError("Registry identity is missing or invalid.")

        if not isinstance(columns, list) or not columns:
            raise ValueError("Registry must contain at least one semantic column.")

        dataset_id = identity.get("dataset_id")
        table_name = identity.get("table_name")
        working_version = identity.get("working_version")
        schema_fingerprint = identity.get("schema_fingerprint")

        if (
            not isinstance(dataset_id, str)
            or not dataset_id.strip()
            or not isinstance(schema_fingerprint, str)
            or not schema_fingerprint.strip()
        ):
            raise ValueError("Registry identity is incomplete.")

        if (
            isinstance(working_version, bool)
            or not isinstance(working_version, int)
            or working_version < 0
        ):
            raise ValueError("Registry working_version is invalid.")

        table_name = self._validate_identifier(table_name)

        allowed_statuses = {"auto", "confirmed", "locked"}

        for column in columns:
            if not isinstance(column, dict):
                raise ValueError("Registry contains an invalid column.")

            if column.get("status") not in allowed_statuses:
                raise ValueError(
                    "Registry approval blocked: every column must have "
                    "status auto, confirmed, or locked."
                )

            # Representative/category values are local evidence only.
            column.pop("values", None)

        with self._lock:
            connection = self._connect()
            transaction_started = False

            try:
                connection.execute("BEGIN TRANSACTION")
                transaction_started = True

                # 1. Verify that the dataset metadata table exists.
                metadata_exists = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.tables
                    WHERE table_name = '_semantidb_metadata'
                    """
                ).fetchone()[0]

                if not metadata_exists:
                    raise ValueError("Analytical table not found.")

                # 2. Retrieve current dataset identity and version.
                result = connection.execute(
                    """
                    SELECT dataset_id, working_version, column_names
                    FROM _semantidb_metadata
                    WHERE table_name = ?
                    """,
                    [table_name],
                ).fetchone()

                if result is None:
                    raise ValueError("Analytical table not found.")

                current_dataset_id = result[0]
                current_working_version = result[1]

                current_columns = (
                    json.loads(result[2])
                    if isinstance(result[2], str)
                    else result[2]
                )

                if current_dataset_id != dataset_id:
                    raise ValueError(
                        "Registry dataset ID does not match "
                        "the current analytical table."
                    )

                if current_working_version != working_version:
                    raise ValueError(
                        "Registry is stale: working version does not match "
                        "the current analytical table."
                    )

                # 3. Retrieve the actual physical table schema.
                schema_rows = connection.execute(
                    """
                    SELECT column_name, data_type
                    FROM information_schema.columns
                    WHERE table_name = ?
                    ORDER BY ordinal_position
                    """,
                    [table_name],
                ).fetchall()

                column_types = {
                    column_name: data_type
                    for column_name, data_type in schema_rows
                }

                if (
                    len(column_types) != len(current_columns)
                    or list(column_types.keys()) != current_columns
                ):
                    raise ValueError(
                        "Analytical table schema does not match metadata."
                    )

                current_schema = {
                    "columns": [
                        {
                            "name": column_name,
                            "data_type": column_types[column_name],
                        }
                        for column_name in current_columns
                    ]
                }

                current_fingerprint = calculate_schema_fingerprint(
                    current_schema
                )

                if current_fingerprint != schema_fingerprint:
                    raise ValueError(
                        "Registry is stale: schema fingerprint does not match "
                        "the current analytical table."
                    )

                # 4. Ensure the registry history table exists.
                self._ensure_semantic_registry_table(connection)

                # 5. Allocate the next registry version.
                latest_version = connection.execute(
                    """
                    SELECT COALESCE(MAX(registry_version), 0)
                    FROM _semantidb_semantic_registries
                    WHERE dataset_id = ? AND table_name = ?
                    """,
                    [dataset_id, table_name],
                ).fetchone()[0]

                registry_version = latest_version + 1
                approved_at = datetime.now(timezone.utc)

                # 6. Persist the approved registry.
                connection.execute(
                    """
                    INSERT INTO _semantidb_semantic_registries
                    (
                        dataset_id,
                        table_name,
                        registry_version,
                        working_version,
                        schema_fingerprint,
                        registry_json,
                        approved_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        dataset_id,
                        table_name,
                        registry_version,
                        working_version,
                        schema_fingerprint,
                        json.dumps(registry_data),
                        approved_at,
                    ],
                )

                connection.execute("COMMIT")
                transaction_started = False

                return {
                    "dataset_id": dataset_id,
                    "table_name": table_name,
                    "registry_version": registry_version,
                    "working_version": working_version,
                    "schema_fingerprint": schema_fingerprint,
                    "approved_at": approved_at.isoformat(),
                }

            except Exception:
                if transaction_started:
                    try:
                        connection.execute("ROLLBACK")
                    except duckdb.Error:
                        pass
                raise

            finally:
                connection.close()

    def get_semantic_registry_versions(
        self,
        dataset_id: str,
        table_name: str,
    ) -> list[dict]:
        """Return approved registry version metadata, newest first."""

        table_name = self._validate_identifier(table_name)

        with self._lock:
            connection = self._connect()

            try:
                table_exists = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.tables
                    WHERE table_name = '_semantidb_semantic_registries'
                    """
                ).fetchone()[0]

                if not table_exists:
                    return []

                rows = connection.execute(
                    """
                    SELECT
                        registry_version,
                        working_version,
                        schema_fingerprint,
                        approved_at
                    FROM _semantidb_semantic_registries
                    WHERE dataset_id = ? AND table_name = ?
                    ORDER BY registry_version DESC
                    """,
                    [dataset_id, table_name],
                ).fetchall()

                return [
                    {
                        "registry_version": row[0],
                        "working_version": row[1],
                        "schema_fingerprint": row[2],
                        "approved_at": row[3].isoformat(),
                    }
                    for row in rows
                ]

            finally:
                connection.close()

    def get_semantic_registry_version(
        self,
        dataset_id: str,
        table_name: str,
        registry_version: int,
    ) -> dict | None:
        """Retrieve one previously approved semantic registry version."""

        table_name = self._validate_identifier(table_name)

        if (
                not isinstance(registry_version, int)
                or isinstance(registry_version, bool)
                or registry_version < 1
           ):
            raise ValueError("Registry version must be a positive integer.")

        with self._lock:
            connection = self._connect()

            try:
                table_exists = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.tables
                    WHERE table_name = '_semantidb_semantic_registries'
                    """
                ).fetchone()[0]

                if not table_exists:
                    return None

                row = connection.execute(
                    """
                    SELECT
                        working_version,
                        schema_fingerprint,
                        registry_json,
                        approved_at
                    FROM _semantidb_semantic_registries
                    WHERE dataset_id = ?
                        AND table_name = ?
                        AND registry_version = ?
                    """,
                    [dataset_id, table_name, registry_version],
                ).fetchone()

                if row is None:
                    return None

                registry_data = (
                    json.loads(row[2])
                    if isinstance(row[2], str)
                    else row[2]
                )

                return {
                    "dataset_id": dataset_id,
                    "table_name": table_name,
                    "registry_version": registry_version,
                    "working_version": row[0],
                    "schema_fingerprint": row[1],
                    "registry": registry_data,
                    "approved_at": row[3].isoformat(),
                }

            finally:
                connection.close()