
import re


SEMANTIC_ALIASES = {
    "date": {
        "date": ["date", "transaction_date", "order_date", "sales_date"],
        "datetime": ["datetime", "timestamp", "created_at", "updated_at"],
    },
    "identifier": {
        "identifier": ["id", "product_id", "customer_id", "order_id", "transaction_id"],
    },
    "dimension": {
        "product": ["product", "product_name", "item", "item_name"],
        "customer": ["customer", "customer_name", "client"],
        "category": ["category", "product_category", "type"],
        "region": ["region", "location", "city", "country"],
        "status": ["status", "order_status", "payment_status"],
    },
    "measure": {
        "revenue": ["revenue", "sales_revenue", "total_revenue"],
        "sales": ["sales", "total_sales"],
        "quantity": ["quantity", "qty", "units", "units_sold"],
        "price": ["price", "unit_price", "selling_price"],
        "cost": ["cost", "total_cost", "unit_cost"],
        "profit": ["profit", "net_profit", "gross_profit"],
    },
}


AMBIGUOUS_TERMS = {
    "amount": "Could represent revenue, cost, payment, or another monetary value.",
    "value": "Could represent a monetary value, quantity, score, or another measurement.",
    "total": "Could represent a monetary total or an aggregated quantity.",
    "number": "Could represent an identifier or a numerical measurement.",
}


def normalize_column_name(column_name: str) -> str:
    """Normalize a column name for deterministic matching."""
    name = column_name.strip().lower()
    name = re.sub(r"[^a-z0-9]+", "_", name)
    return name.strip("_")


def _is_numeric(data_type: str) -> bool:
    numeric_types = {
        "TINYINT", "SMALLINT", "INTEGER", "BIGINT",
        "HUGEINT", "UTINYINT", "USMALLINT", "UINTEGER",
        "UBIGINT", "FLOAT", "DOUBLE", "REAL",
        "DECIMAL", "NUMERIC",
    }

    normalized_type = data_type.upper()

    return (
        normalized_type in numeric_types
        or normalized_type.startswith("DECIMAL(")
    )


def _is_date(data_type: str) -> bool:
    normalized_type = data_type.upper()

    return (
        normalized_type == "DATE"
        or "TIMESTAMP" in normalized_type
        or normalized_type == "TIME"
    )


def _is_text(data_type: str) -> bool:
    return data_type.upper() in {
        "VARCHAR", "TEXT", "STRING", "CHAR"
    }


def _is_boolean(data_type: str) -> bool:
    return data_type.upper() == "BOOLEAN"


def _is_compatible(semantic_type: str, data_type: str) -> bool:
    """Check whether the structural type supports a candidate meaning."""
    if semantic_type in {"date", "datetime"}:
        return _is_date(data_type)

    if semantic_type == "identifier":
        return True

    if semantic_type == "measure":
        return _is_numeric(data_type)

    if semantic_type == "dimension":
        return _is_text(data_type) or _is_boolean(data_type)

    return False


def _find_exact_matches(normalized_name: str, data_type: str) -> list:
    """Find exact known-alias matches."""
    matches = []

    for semantic_type, concepts in SEMANTIC_ALIASES.items():
        for canonical_name, aliases in concepts.items():
            if normalized_name in aliases:
                if _is_compatible(semantic_type, data_type):
                    matches.append({
                        "semantic_type": semantic_type,
                        "canonical_name": canonical_name,
                        "confidence": "high",
                        "origin": "known_alias",
                        "rationale": (
                            f"Column name exactly matches the known "
                            f"business concept '{canonical_name}', "
                            f"and its data type is compatible."
                        ),
                    })

    return matches


def _find_partial_matches(normalized_name: str, data_type: str) -> list:
    """
    Find plausible concept matches within a compound column name.

    These matches remain provisional because the additional words
    may change the intended business meaning.
    """
    name_tokens = set(normalized_name.split("_"))
    matches = []

    for semantic_type, concepts in SEMANTIC_ALIASES.items():
        for canonical_name, aliases in concepts.items():

            if not _is_compatible(semantic_type, data_type):
                continue

            alias_tokens = set()

            for alias in aliases:
                alias_tokens.update(alias.split("_"))

            # A partial match requires a meaningful shared token.
            shared_tokens = name_tokens.intersection(alias_tokens)

            if shared_tokens and normalized_name not in aliases:
                matches.append({
                    "semantic_type": semantic_type,
                    "canonical_name": canonical_name,
                    "confidence": "medium",
                    "origin": "partial_name_match",
                    "rationale": (
                        f"Column name contains a recognized term "
                        f"associated with '{canonical_name}', but "
                        f"the complete name is not an exact alias. "
                        f"Mapping remains provisional."
                    ),
                })

    return matches


def generate_semantic_candidates(schema: dict) -> dict:
    """
    Generate deterministic semantic candidates from an extracted schema.

    High-confidence candidates come from exact aliases.
    Medium-confidence candidates come from partial name matches.
    Ambiguous terms receive low confidence.

    Candidates are suggestions only. They are not finalized or persisted.
    """

    if not isinstance(schema, dict):
        raise ValueError("Schema must be a dictionary.")

    columns = schema.get("columns")

    if not isinstance(columns, list) or not columns:
        raise ValueError("Schema must contain valid columns.")

    results = []

    for column in columns:
        if not isinstance(column, dict):
            raise ValueError("Each schema column must be a dictionary.")

        if "name" not in column or "data_type" not in column:
            raise ValueError("Each column must contain name and data_type.")

        original_name = column["name"]
        data_type = column["data_type"]

        if not isinstance(original_name, str) or not original_name.strip():
            raise ValueError("Column name must be a non-empty string.")

        if not isinstance(data_type, str) or not data_type.strip():
            raise ValueError("Column data type must be a non-empty string.")

        normalized_name = normalize_column_name(original_name)

        # 1. Exact matching takes priority.
        candidates = _find_exact_matches(normalized_name, data_type)

        # 2. Try partial matching only when no exact match exists.
        if not candidates:
            candidates = _find_partial_matches(normalized_name, data_type)

        # 3. Ambiguous terms must not be treated as reliable mappings.
        if not candidates and normalized_name in AMBIGUOUS_TERMS:
            candidates.append({
                "semantic_type": "unknown",
                "canonical_name": normalized_name,
                "confidence": "low",
                "origin": "ambiguous_name",
                "rationale": AMBIGUOUS_TERMS[normalized_name],
            })

        results.append({
            "column_name": original_name,
            "normalized_name": normalized_name,
            "data_type": data_type,
            "candidates": candidates,
            "status": "candidate_found" if candidates else "unresolved",
        })

    return {
        "table_name": schema.get("table_name"),
        "dataset_id": schema.get("dataset_id"),
        "working_version": schema.get("working_version"),
        "columns": results,
    }
