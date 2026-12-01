"""List OpenAI models available to this API key (used to pick main/dev/embedding models).

Usage: python scripts/list_models.py
"""
import sys

from openai import OpenAI

from flowmedic.config import MAIN_MODEL_PREFERENCE, get_settings

INTERESTING = ("gpt", "o1", "o3", "o4", "embedding")


def main() -> None:
    settings = get_settings()
    if not settings.openai_api_key:
        sys.exit("OPENAI_API_KEY is not set (put it in .env).")
    client = OpenAI(api_key=settings.openai_api_key)
    names = sorted(m.id for m in client.models.list())
    for name in names:
        if any(key in name for key in INTERESTING):
            print(name)
    print(f"\nConfigured: model={settings.model} dev_model={settings.dev_model} "
          f"embed_model={settings.embed_model}")
    available = set(names)
    for name in (settings.model, settings.dev_model, settings.embed_model):
        print(f"  {name}: {'available' if name in available else 'NOT AVAILABLE'}")
    main = next((m for m in MAIN_MODEL_PREFERENCE if m in available), None)
    print(f"First available main model in preference order {MAIN_MODEL_PREFERENCE}: {main}")


if __name__ == "__main__":
    main()
