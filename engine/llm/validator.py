from engine.llm.models import OllamaClassificationResponse


def validate_candidate_results(
    response: OllamaClassificationResponse,
    candidate_ids: list[str],
):
    expected_ids = set(candidate_ids)
    received_ids = [
        result.candidate_id for result in response.results
    ]
    received_set = set(received_ids)

    if len(expected_ids) != len(candidate_ids):
        raise ValueError("Python candidate IDs contain duplicates.")

    if len(received_ids) != len(received_set):
        raise ValueError("Ollama returned duplicate candidate IDs.")

    unknown_ids = received_set - expected_ids
    missing_ids = expected_ids - received_set

    if unknown_ids or missing_ids:
        raise ValueError(
            f"Invalid candidate results. "
            f"Unknown IDs: {sorted(unknown_ids)}. "
            f"Missing IDs: {sorted(missing_ids)}."
        )

    return {
        result.candidate_id: result
        for result in response.results
    }