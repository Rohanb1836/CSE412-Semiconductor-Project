"""Manual connection test: python -m backend.check_gemini.

Sends one fixed, non-project prompt. Does not print the API key.
"""

from pathlib import Path

from dotenv import load_dotenv

from .gemini import GeminiError, GeminiTextGenerator


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    try:
        text = GeminiTextGenerator().generate(
            "Reply with exactly: Gemini connection works.",
            "This is an API connectivity check. Follow the requested response format.",
        )
    except GeminiError as exc:
        print(f"{exc.code}: {exc.message}")
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
