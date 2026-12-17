
import json

from engine.llm.client import generate_response, OllamaClientError
from engine.llm.models import OllamaClassificationResponse
from engine.llm.validator import validate_candidate_results


def build_candidate_context(
    rows,
    candidates,
    rows_before=3,
    rows_after=5,
):
    """Build limited worksheet context for each candidate."""

    contexts = []

    for index, candidate in enumerate(candidates):
        header_index = candidate["header_row"] - 1
        columns = candidate["column_indexes"]

        def extract_row(row):
            return [
                row[col] if col < len(row) else None
                for col in columns
            ]

        context_before = [
            extract_row(rows[i])
            for i in range(
                max(0, header_index - rows_before),
                header_index,
            )
        ]

        context_after = [
            extract_row(rows[i])
            for i in range(
                header_index + 1,
                min(len(rows), header_index + 1 + rows_after),
            )
        ]

        contexts.append({
            "candidate_id": f"candidate_{index + 1}",
            "header_row": candidate["header_row"],
            "candidate_row": extract_row(rows[header_index]),
            "context_before": context_before,
            "context_after": context_after,
        })

    return contexts



def classify_candidates(rows, candidates):
    """
    Classify every Python-discovered candidate using local Ollama.
    Original candidates are preserved if classification fails.
    """

    if not candidates:
        return {
            "success": True,
            "candidates": candidates,
            "classifications": {},
            "warning": None,
        }

    try:
        print("1. Building candidate context...")
        contexts = build_candidate_context(rows, candidates)
        print("2. Candidate context built:", contexts)

       
        expected_ids = [
            context["candidate_id"] for context in contexts
        ]

        
        prompt = f"""
You are an expert spreadsheet structure analyst.

Your task is to identify the role of EVERY candidate row.

Available classifications:
- table_header
- title
- description
- subtotal_or_summary
- ambiguous

IMPORTANT:
A header describes the columns of the records that follow it.
A data row contains actual values belonging to those columns.

Example:
Header: ["Customer", "City", "Segment"]
Records:
["Asha", "Pune", "Retail"]
["Riya", "Mumbai", "Corporate"]

Correct interpretation:
- ["Customer", "City", "Segment"] = table_header
- ["Asha", "Pune", "Retail"] = ambiguous
- ["Riya", "Mumbai", "Corporate"] = ambiguous

Classification guidance:
1. Compare each candidate with the rows surrounding it.
2. Identify whether it describes the fields of following records.
3. Do not classify ordinary record values as descriptions.
4. A description must contain explanatory text.
5. When a candidate is neither a header, title, description, nor subtotal, classify it as ambiguous.
6. Classify every candidate exactly once.
7. Preserve every candidate ID exactly.

Required candidate IDs:
{json.dumps(expected_ids)}

Candidate context:
{json.dumps(contexts, default=str, ensure_ascii=False)}

Return ONLY JSON using this exact structure:
{{
  "results": [
    {{
      "candidate_id": "candidate_1",
      "classification": "table_header",
      "confidence": "high",
      "reason": "Describes the columns of the following records."
    }}
  ]
}}
"""

        print("3. Sending request to Ollama...")
        raw_response = generate_response(prompt, timeout=180)


        print("4. Ollama response received:")
        print(raw_response)

        parsed_response = json.loads(raw_response)

        validated_response = OllamaClassificationResponse.model_validate(
            parsed_response
        )

        candidate_ids = [
            context["candidate_id"] for context in contexts
        ]

        classifications = validate_candidate_results(
            validated_response,
            candidate_ids,
        )

        print("5. Classification validation successful.")

        return {
            "success": True,
            "candidates": candidates,
            "classifications": classifications,
            "warning": None,
        }

    except Exception as exc:
        print("CLASSIFIER ERROR:", repr(exc))

        return {
            "success": False,
            "candidates": candidates,
            "classifications": {},
            "warning": f"LLM classification unavailable: {exc}",
        }
