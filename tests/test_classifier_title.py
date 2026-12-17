
from engine.ingest.table_detector import discover_header_candidates
from engine.llm.classifier import classify_candidates


def main():
    
    rows = [
        ("Monthly Sales Report", None, None),
        ("Sales performance for January 2026", None, None),
        (None, None, None),
        ("Date", "Product", "Revenue"),
        ("2026-01-01", "Laptop", 55000),
        ("2026-01-02", "Mobile", 25000),
        ("2026-01-03", "Tablet", 18000),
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


if __name__ == "__main__":
    main()
