"""Primary CLI entrypoint for `arsenal` and `paper-arsenal`."""

from __future__ import annotations

from paper_arsenal.cli import main as _pa_main


def main(argv: list[str] | None = None) -> int:
    return _pa_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
