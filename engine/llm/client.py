
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from engine.llm.models import OllamaClassificationResponse


OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_MODEL = "qwen2.5:3b"


class OllamaClientError(Exception):
    """Raised when the local Ollama request fails."""


def generate_response(
    prompt: str,
    model: str = DEFAULT_MODEL,
    timeout: int = 120,
) -> str:
    """Send a prompt to the local Ollama server and return its response."""

    payload = {
    "model": model,
    "prompt": prompt,
    "stream": False,
    "format": OllamaClassificationResponse.model_json_schema(),
    "options": {
        "temperature": 0,
        "num_predict": 500,
    },
}

    request = Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))

    except HTTPError as exc:
        raise OllamaClientError(
            f"Ollama returned HTTP {exc.code}: {exc.reason}"
        ) from exc

    except (URLError, TimeoutError, OSError) as exc:
        raise OllamaClientError(
            f"Could not connect to Ollama: {exc}"
        ) from exc

    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise OllamaClientError(
            "Ollama returned an invalid API response."
        ) from exc

    generated_text = result.get("response")

    if not isinstance(generated_text, str) or not generated_text.strip():
        raise OllamaClientError(
            "Ollama returned an empty or invalid response."
        )

    return generated_text.strip()
