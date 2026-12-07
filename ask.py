"""Ask OptiBot a question from the command line, grounded on the synced store.

Usage: python ask.py "How do I add a YouTube video?"
"""

from __future__ import annotations

import sys

from kbsync.config import load_settings
from kbsync.prompt import SYSTEM_PROMPT
from kbsync.stores import make_store


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    question = " ".join(sys.argv[1:]) or "How do I add a YouTube video?"
    settings = load_settings()
    store = make_store(settings)
    answer = store.ask(question, SYSTEM_PROMPT, settings.model)
    print(f"[{settings.provider} / {settings.model}]\nQ: {question}\n\n{answer}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
