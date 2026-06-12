#!/usr/bin/env python3
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from poly_analyzer import analyze, format_text  # noqa: E402


if __name__ == "__main__":
    data = analyze()
    if "--json" in sys.argv:
        print(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    else:
        print(format_text(data))
