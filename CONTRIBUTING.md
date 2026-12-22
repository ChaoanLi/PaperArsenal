# Contributing to PaperArsenal

Contributions that improve deterministic manuscript checks, venue rules, numerical provenance, or reproducible packaging are welcome.

## Development setup

PaperArsenal targets Python 3.10+ with zero third-party runtime dependencies (`pytest` is used for tests):

```sh
git clone https://github.com/ChaoanLi/PaperArsenal.git
cd PaperArsenal
python -m pip install -e .
python -m pip install pytest
```

## Required checks before opening a pull request

1. **Paired positive and negative fixtures**: Any new lint, provenance, or policy check (`src/paper_arsenal/company/rules.py`, `skills/paper-rigor/`, `skills/academic-writing/`) must include at least one defective positive test (verifying `FAIL` / `CONTRADICTED` / `UNBOUND`) and one clean negative control (verifying `PASS` / `0` false positives).
2. **Bundled skill digest synchronization**: Whenever files under `skills/` change, update `skills/bundle_manifest.json` and verify:
   ```sh
   python tools/sync_bundled_skills.py
   python tools/sync_bundled_skills.py --check
   ```
3. **Language and privacy invariants**: All English Markdown documentation (every `.md` file other than `README.zh-CN.md`) must remain English-only (`0` CJK characters), and fixtures must use synthetic or public textbook benchmarks with zero personal or unpublished-manuscript paths.
4. **Full test suite and whitespace check**:
   ```sh
   git diff --check
   python -m pytest
   ```
