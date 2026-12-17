
import json

from engine.llm.client import generate_response
from engine.llm.models import OllamaClassificationResponse
from engine.llm.validator import validate_candidate_results


def main():
    candidate_ids = ["candidate_1"]

    prompt = """
    Classify the following spreadsheet candidate.

    Allowed classifications:
    table_header, title, description,
    subtotal_or_summary, ambiguous

    Allowed confidence:
    high, medium, low

    Return ONLY JSON in this exact structure:

    {
      "results": [
        {
          "candidate_id": "candidate_1",
          "classification": "table_header",
          "confidence": "high",
          "reason": "Contains column labels."
        }
      ]
    }

    Candidate:
    candidate_id: candidate_1
    row: ["Date", "Product", "Revenue"]

    Return exactly one result.
    """

    try:
        raw_response = generate_response(prompt)

        # Step 1: Parse JSON
        parsed_response = json.loads(raw_response)

        # Step 2: Validate response structure and field types
        validated_response = (
            OllamaClassificationResponse.model_validate(
                parsed_response
            )
        )

        # Step 3: Validate candidate IDs
        validated_results = validate_candidate_results(
            validated_response,
            candidate_ids,
        )

        print("\nClassification successful!")

        for candidate_id, result in validated_results.items():
            print(f"\nCandidate: {candidate_id}")
            print(f"Classification: {result.classification}")
            print(f"Confidence: {result.confidence}")
            print(f"Reason: {result.reason}")

    except Exception as exc:
        print(f"\nClassification failed: {exc}")
        print("Original Python candidates remain available for review.")


if __name__ == "__main__":
    main()
