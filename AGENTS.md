# PaperArsenal repository instructions

For deployment or project onboarding, follow [AGENT_GUIDE.md](AGENT_GUIDE.md). Run `arsenal align --dir . --discover --json` in the target workspace before asking up to five alignment questions.

For research work, follow the [research and revision protocol](handbook/SUPERVISOR_PLAYBOOK.md). It covers archives, manuscript isolation, primary-source tracing, field-gap claims, peer calibration, independent audits and milestone reviews. Keep generated state outside `paper/`.

For repository changes, check [implementation and test references](CAPABILITIES.md). Run `python tools/sync_bundled_skills.py --check`, `python -m pytest -q` and `git diff --check`. Keep Markdown in English except for `README.zh-CN.md`.
