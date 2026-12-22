# Checking revisions for regressions

Use the [layer definitions](../src/paper_arsenal/contracts/layered_constraints.json) to decide what a pass may change. The [monitor](../src/paper_arsenal/ratchet/monitor.py) tracks selected checks across revisions.

| Layer | Review focus |
|---|---|
| L0 | File ownership, protected ranges and scope |
| L1 | Evidence, quantifiers and theorem statements |
| L2 | Claims, supporting results and experiments |
| L3 | Section order, navigation and notation |
| L4 | Prose, attribution and displays |
| L5 | Page layout and submission checks |

Start with a backed-up, reviewed baseline. Inspect the result before advancing a layer.

```sh
arsenal ratchet adopt --project-dir . --venue ICML
arsenal ratchet check --project-dir . --venue ICML --layer L3
```

Inspect the diff even when counts are unchanged. A theorem can change meaning without changing the number of formulas. If the scientific target changes, document the reason and review the baseline again.
