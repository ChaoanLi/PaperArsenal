"""Allow `python -m foundry` backward compatibility."""

from paper_arsenal.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
