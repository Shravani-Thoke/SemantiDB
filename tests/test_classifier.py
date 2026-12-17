from engine.ingest.table_detector import discover_header_candidates
from engine.llm.classifier import classify_candidates
from engine.ingest.table_detector import (
    get_column_groups,
    has_header_labels,
    has_header_type_contrast,
)
from engine.ingest.sheet_profiler import header_candidate_score


def main():
    rows = [
        ("Customer", "City", "Segment"),
        ("Asha", "Pune", "Retail"),
        ("Riya", "Mumbai", "Corporate"),
        ("Neha", "Delhi", "Retail"),
    ]

    candidates = discover_header_candidates(rows)

    print("\nPython candidates:")
    print(candidates)

    result = classify_candidates(rows, candidates)

    print("\nClassification successful:", result["success"])
    print("Warning:", result["warning"])

    for candidate_id, classification in result["classifications"].items():
        print(f"\n{candidate_id}")
        print("Classification:", classification.classification)
        print("Confidence:", classification.confidence)
        print("Reason:", classification.reason)

    print("\nOriginal candidates preserved:")
    print(result["candidates"] == candidates)


if __name__ == "__main__":
    main()