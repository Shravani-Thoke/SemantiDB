from engine.ingest.models import SheetProfile



def score_table_region(region):
    """Score one detected table using deterministic rules."""

    reasons = []

    row_count = region.data_row_count
    column_count = len(region.column_names)

    # 1. Table detection: 30 points
    if row_count <= 0 or column_count < 2:
        return 0.0, ["No usable table region: 0/30"]

    detection_score = 30
    reasons.append("Valid table detected: 30/30")

    # 2. Header quality: 25 points
    confidence_score = (
        min(max(region.header_confidence, 0.0), 1.0) * 15
    )

    meaningful_headers = sum(
        1
        for name in region.column_names
        if name.strip()
        and not name.lower().startswith("column_")
    )

    header_name_score = (
        meaningful_headers / column_count
    ) * 10

    header_score = confidence_score + header_name_score

    reasons.append(
        f"Header quality: {header_score:.1f}/25"
    )

    # 3. Data completeness: 20 points
    density = min(max(region.data_density, 0.0), 1.0)
    completeness_score = density * 20

    reasons.append(
        f"Data completeness: {completeness_score:.1f}/20"
    )

    # 4. Analytical suitability: 15 points
    types = set(region.column_types.values())

    numeric_score = 6 if "numeric" in types else 0
    date_score = 4 if "date" in types else 0
    category_score = 5 if "text" in types else 0

    analytical_score = (
        numeric_score + date_score + category_score
    )

    reasons.append(
        f"Analytical suitability: {analytical_score}/15"
    )

    # 5. Usable size: 10 points
    if row_count >= 10:
        row_score = 6
    elif row_count >= 5:
        row_score = 4
    elif row_count >= 2:
        row_score = 2
    else:
        row_score = 0

    if column_count >= 3:
        column_score = 4
    elif column_count == 2:
        column_score = 2
    else:
        column_score = 0

    size_score = row_score + column_score

    reasons.append(
        f"Usable size: {size_score}/10"
    )

    total_score = (
        detection_score
        + header_score
        + completeness_score
        + analytical_score
        + size_score
    )

    reasons.append(
        f"Total suitability: {total_score:.1f}/100"
    )

    return round(total_score, 2), reasons


def score_sheet(profile):
    """Score a worksheet using its best detected table."""

    if not profile.table_regions:
        return 0.0, ["No valid detected table found"]

    scored_tables = []

    for region in profile.table_regions:
        score, reasons = score_table_region(region)
        scored_tables.append((score, reasons, region))

    best_score, best_reasons, best_region = max(
        scored_tables,
        key=lambda item: item[0]
    )

    reasons = [
        f"Best table starts at header row: {best_region.header_row}",
        *best_reasons,
        (
            f"Evaluated {len(scored_tables)} table(s); "
            "highest-scoring table used."
        )
    ]

    return best_score, reasons


def rank_sheets(profiles: list):
    """Rank worksheets using their best detected table."""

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

    # A recommendation is a suggestion, not an automatic selection.
    if recommendations and recommendations[0]["score"] >= 45:
        recommendations[0]["recommended"] = True

    return recommendations
