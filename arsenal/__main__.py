"""Allow running `python -m arsenal` universally on Windows, macOS, Linux, and Slurm HPC."""

from arsenal.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
