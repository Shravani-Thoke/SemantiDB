from engine.ingest.models import SheetProfile


def score_sheet(profile: SheetProfile):
    if profile.is_empty:
        return 0.0, ["Sheet is empty"]

    reasons = []

    # Row suitability
    row_score = min(profile.non_empty_rows / 100, 1) * 100

    if profile.non_empty_rows >= 10:
        reasons.append("Contains multiple data rows")

    # Column suitability
    column_score = min(profile.non_empty_columns / 5, 1) * 100

    if profile.non_empty_columns >= 3:
        reasons.append("Contains multiple columns")

    # Density
    density_score = profile.data_density * 100

    if profile.data_density >= 0.7:
        reasons.append("Has a relatively dense table structure")

    # Header availability
    header_score = 100 if profile.header_row is not None else 0

    if header_score:
        reasons.append("Potential header row detected")

    # Data type diversity
    types = set(profile.column_types.values()) - {"empty"}
    type_score = min(len(types) / 3, 1) * 100

    if len(types) >= 2:
        reasons.append("Contains multiple data types")

    # Non-empty data
    non_empty_score = (
        100 if profile.non_empty_rows > 0 else 0
    )

    final_score = (
        row_score * 0.15
        + column_score * 0.15
        + density_score * 0.15
        + header_score * 0.20
        + type_score * 0.20
        + non_empty_score * 0.15
    )

    return round(final_score, 2), reasons


def rank_sheets(profiles: list[SheetProfile]):
    recommendations = []

    for profile in profiles:
        score, reasons = score_sheet(profile)

        recommendations.append({
            "sheet_name": profile.sheet_name,
            "score": score,
            "reasons": reasons,
            "recommended": False
        })

    recommendations.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    # Recommend only if the best sheet meets a minimum
    # structural suitability threshold.
    if recommendations and recommendations[0]["score"] >= 45:
        recommendations[0]["recommended"] = True

    return recommendations
