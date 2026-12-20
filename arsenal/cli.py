"""Primary CLI entrypoint for `arsenal` and `paper-arsenal`."""

from __future__ import annotations

from foundry.cli import main as _foundry_main


def main(argv: list[str] | None = None) -> int:
    return _foundry_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
