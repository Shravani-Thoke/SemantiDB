
def extract_schema(table_info: dict) -> dict:
    """
    Convert DuckDB table metadata into a validated schema
    representation for the Semantic Layer.
    """

    required_fields = {
        "table_name",
        "dataset_id",
        "working_version",
        "row_count",
        "columns",
        "column_types",
    }

    missing_fields = required_fields - table_info.keys()

    if missing_fields:
        raise ValueError(
            f"Missing table metadata fields: {sorted(missing_fields)}"
        )

    columns = table_info["columns"]
    column_types = table_info["column_types"]

    if not isinstance(columns, list) or not columns:
        raise ValueError("Table metadata contains no valid columns.")

    if not isinstance(column_types, dict):
        raise ValueError("Column type metadata must be a dictionary.")

    if len(columns) != len(set(columns)):
        raise ValueError("Duplicate column names found in table metadata.")

    if set(columns) != set(column_types):
        raise ValueError(
            "Column names and column types do not match."
        )

    schema_columns = [
        {
            "name": column_name,
            "data_type": column_types[column_name],
        }
        for column_name in columns
    ]

    return {
        "table_name": table_info["table_name"],
        "dataset_id": table_info["dataset_id"],
        "working_version": table_info["working_version"],
        "row_count": table_info["row_count"],
        "columns": schema_columns,
    }
