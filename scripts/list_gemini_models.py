"""List the Gemini models available to the configured API key.

Usage: uv run python scripts/list_gemini_models.py
Makes a (free) model-listing API call; it does not run any generation.
"""

import sys

from google import genai

from findora.config import get_settings


def main() -> int:
    settings = get_settings()
    if settings.gemini_api_key is None:
        print("GEMINI_API_KEY is not configured.", file=sys.stderr)
        return 1

    client = genai.Client(api_key=settings.gemini_api_key.get_secret_value())
    for model in client.models.list():
        print(model.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
