"""Allow running `python -m foundry` directly without installation."""

from __future__ import annotations

import sys

from paper_arsenal.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
