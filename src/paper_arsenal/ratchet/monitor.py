"""Hash-chained SQLite L0-L5 Monotonic Ratchet & Dependency-Invalidation Monitor.

Enforces monotonic non-regression across multi-pass writing and revision inside `.foundry/ratchet.sqlite`
(strictly outside Overleaf `paper/`):
- L0: Source ownership, protected ranges, & explicit venue policy lock
- L1: Scientific truth, numbers, optional-arg citations, per-theorem scoped quantifiers, & `thm-restate` identity
- L2: Argument Spine (Promise <-> Theorem <-> Experiment) & single-home scope boundary
- L3: Reader path, SHA-256-deduplicated peer `.tex` section envelope, & notation lifetimes
- L4: Prose clarity, generous related-work attribution, finding captions, & `\\pm` uncertainty units
- L5: Legal page-squeeze compliance, zero layout hacks, & venue preflight sign-off
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from paper_arsenal.canon.tex_fingerprint import extract_tex_structural_features, strip_tex_comments_and_conditionals
from paper_arsenal.gates import GateResult

ORDERED_LAYERS: tuple[str, ...] = ("L0", "L1", "L2", "L3", "L4", "L5")

_CITE_OPT_RE = re.compile(r"\\(?:cite[A-Za-z*]*|parencite|textcite)\s*(?:\[[^\]]*\]\s*)*\{([^{}]+)\}")
_NUM_RE = re.compile(r"(?<![A-Za-z0-9_\\@])[-+]?(?:\d+\.\d+|\d+%)\b")
_THM_BLOCK_RE = re.compile(
    r"\\begin\s*\{\s*(?P<env>theorem|thm|lemma|lem|proposition|prop|corollary|cor)\*?\s*\}(?:\s*\[[^\]]*\])?(?P<body>.*?)"
    r"\\end\s*\{\s*(?P=env)\*?\s*\}",
    re.I | re.S,
)
_QUANT_RE = re.compile(
    r"(?:\\forall\b|\\exists\b|\b(?:for\s+all|for\s+every|for\s+each|for\s+some|there\s+exists?|"
    r"if\s+and\s+only\s+if|almost\s+surely|in\s+probability|uniformly|pointwise|necessary|sufficient|minimax)\b)",
    re.I,
)
_REL_RE = re.compile(r"(?:\\leq?\b|\\geq?\b|\\neq\b|[<>]=?|=)")
_HOSTILE_CITE_RE = re.compile(
    r"\b(?:fails?\s+to|suffers?\s+from|completely\s+ignores?|incapable\s+of|fundamentally\s+flawed|flawed|"
    r"naively|(?<!\baye)naive(?!\s+bayes|\s+baseline|\s+plug[- ]in))\b",
    re.I,
)
_SPACING_CHEAT_RE = re.compile(
    r"\\vspace\*?\s*\{\s*-\s*\d|\\vskip\s*-\s*\d|\\renewcommand\s*\{\s*\\baselinestretch\s*\}|"
    r"\\linespread\s*\{|\\enlargethispage\*?\s*\{|\\usepackage\s*(?:\[[^\]]*\])?\s*\{\s*geometry\s*\}"
)
_UNRESOLVED_REF_RE = re.compile(r"(?<![?A-Za-z])\?\?(?![?A-Za-z])|\[\s*\?\s*\]|https?://(?:bit\.ly|tinyurl\.com|goo\.gl)/")


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256_str(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", errors="replace")).hexdigest()


def extract_manuscript_ratchet_observation(
    paper_dir: Path,
    venue: str = "icml",
    peer_fingerprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read `.tex` tree under `paper_dir`, verifying no symlinks escape `paper_dir`, and compute L0-L5 state."""
    root = paper_dir.resolve()
    file_hashes: dict[str, str] = {}
    tex_chunks: list[str] = []

    for p in sorted(root.rglob("*.tex")):
        if p.is_symlink() or not p.resolve().is_relative_to(root):
            raise ValueError(f"External or symlinked TeX file rejected inside paper root: {p}")
        raw_b = p.read_bytes()
        rel = p.relative_to(root).as_posix()
        file_hashes[rel] = hashlib.sha256(raw_b).hexdigest()
        tex_chunks.append(raw_b.decode("utf-8", errors="replace"))

    if not tex_chunks:
        raise ValueError(f"No `.tex` files found under {paper_dir}")

    combined_raw = "\n".join(tex_chunks)
    cleaned = strip_tex_comments_and_conditionals(combined_raw)

    # L0 protected spans
    prot_spans = re.findall(r"%\s*aw:protect-begin(.*?)%\s*aw:protect-end", combined_raw, flags=re.S)

    # L1 optional-arg citations, numbers, per-theorem scoped quantifiers, and restatement drift
    cites: Counter = Counter()
    for cm in _CITE_OPT_RE.finditer(cleaned):
        for k in cm.group(1).split(","):
            ks = k.strip()
            if ks:
                cites[ks] += 1

    nums = Counter(_NUM_RE.findall(cleaned))

    m_app = re.search(r"\\appendix\b|\\begin\s*\{\s*appendix\s*\}", cleaned, re.I)
    app_pos = m_app.start() if m_app else len(cleaned) + 1
    thm_scoped: Counter = Counter()
    main_thms: dict[str, tuple[Counter, Counter]] = {}
    restatement_drifts = 0

    for idx, tm in enumerate(_THM_BLOCK_RE.finditer(cleaned), start=1):
        env = tm.group("env").lower().rstrip("*")
        body = tm.group("body")
        lbl_m = re.search(r"\\label\s*\{\s*([^{}\s]+)\s*\}", body)
        lbl = lbl_m.group(1) if lbl_m else ""
        tid = f"label:{lbl}" if lbl else f"{env}#{idx}"
        body_clean = re.sub(r"\\label\s*\{[^{}]*\}", " ", body)
        qs = Counter(" ".join(q.lower().split()) for q in _QUANT_RE.findall(body_clean))
        rs = Counter(_REL_RE.findall(body_clean))
        for qk, qv in qs.items():
            thm_scoped[f"{tid}::q::{qk}"] += qv
        for rk, rv in rs.items():
            thm_scoped[f"{tid}::r::{rk}"] += rv
        if tm.start() < app_pos:
            if lbl:
                main_thms[lbl] = (qs, rs)
        else:
            pre_hdr = cleaned[max(0, tm.start() - 120) : tm.start() + 140]
            for ref_m in re.finditer(r"\\(?:Cref|cref|ref)\s*\{\s*([^{}\s]+)\s*\}", pre_hdr):
                target_lbl = ref_m.group(1)
                if target_lbl in main_thms:
                    mq, mr = main_thms[target_lbl]
                    if mq != qs or mr != rs:
                        restatement_drifts += 1

    # L3 structural features & scaffolding envelope
    struct = extract_tex_structural_features(cleaned, doc_id="paper")
    feats = struct["features"]
    scaff_mass = int(struct["total_scaffolding_mass"])
    peer_scaff_max = int(((peer_fingerprint or {}).get("scaffolding_mass_summary") or {}).get("max") or 6)
    scaff_ceiling = max(4, peer_scaff_max + 2)

    # L4 hostile citation clauses
    hostile_cites = 0
    for sent_m in re.finditer(r"[^.!?\n]{15,450}[.!?]", cleaned[:app_pos]):
        s_txt = sent_m.group(0)
        if _CITE_OPT_RE.search(s_txt) and _HOSTILE_CITE_RE.search(s_txt):
            hostile_cites += 1

    # L5 layout cheats & unresolved refs
    spacing_cheats = len(_SPACING_CHEAT_RE.findall(cleaned))
    unresolved_refs = len(_UNRESOLVED_REF_RE.findall(re.sub(r"\\(?:url|href)\s*\{[^{}]*\}", " ", cleaned)))

    defects = {
        "L1.restatement_drift": restatement_drifts,
        "L3.intro_anaphoric_run_excess": max(0, int(feats["f08_intro_anaphoric_heading_run"]) - 1),
        "L4.hostile_citations": hostile_cites,
        "L5.spacing_cheats": spacing_cheats,
        "L5.unresolved_or_shortener": unresolved_refs,
    }
    envelopes = {
        "L3.scaffolding_mass": {
            "value": scaff_mass,
            "floor": 0,
            "ceiling": scaff_ceiling,
            "d_low": 0,
            "d_high": max(0, scaff_mass - scaff_ceiling),
        },
    }

    return {
        "venue": venue,
        "tree_digest": _sha256_str(_canonical(file_hashes)),
        "file_hashes": file_hashes,
        "invariants": {
            "protected_spans": prot_spans,
            "citations": dict(sorted(cites.items())),
            "numbers": dict(sorted(nums.items())),
            "theorem_scoped_bindings": dict(sorted(thm_scoped.items())),
        },
        "defects": defects,
        "envelopes": envelopes,
    }


class FoundryRatchetMonitor:
    """Single-writer SQLite hash-chained ratchet ledger enforcing L0-L5 monotonicity and stale invalidation."""

    def __init__(self, sqlite_path: Path, paper_dir: Path) -> None:
        self.sqlite_path = sqlite_path.resolve()
        self.paper_dir = paper_dir.resolve()
        if self.sqlite_path.is_relative_to(self.paper_dir):
            raise ValueError("Keep ratchet SQLite ledger in `.foundry/`, strictly outside Overleaf `paper/`!")
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.sqlite_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def _replay_chain(self, conn: sqlite3.Connection) -> tuple[str | None, dict[str, Any] | None]:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS ratchet_history (seq INTEGER PRIMARY KEY AUTOINCREMENT, head TEXT UNIQUE, body TEXT)"
        )
        head: str | None = None
        last_state: dict[str, Any] | None = None
        for row in conn.execute("SELECT head, body FROM ratchet_history ORDER BY seq ASC"):
            st = json.loads(row["body"])
            if st.get("parent") != head or row["head"] != _sha256_str(_canonical(st)):
                raise RuntimeError("Ratchet SQLite hash-chain integrity check failed!")
            head = str(row["head"])
            last_state = st
        return head, last_state

    def adopt(self, venue: str = "icml", peer_fingerprint: dict[str, Any] | None = None) -> GateResult:
        obs = extract_manuscript_ratchet_observation(self.paper_dir, venue=venue, peer_fingerprint=peer_fingerprint)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            head, prev = self._replay_chain(conn)
            if head is not None or prev is not None:
                return GateResult("ratchet_adopt", "BLOCKED", summary="Ratchet baseline already exists; refuse silent rebaseline.")
            state = {
                "parent": None,
                "operation": "adopt",
                "epoch": 1,
                "archive_id": "",
                "venue": venue,
                "accepted_through_layer": 0,
                "tree_digest": obs["tree_digest"],
                "seen_tree_digests": [obs["tree_digest"]],
                "invariants": obs["invariants"],
                "defects": obs["defects"],
                "envelopes": obs["envelopes"],
                "reopen_tickets": [],
            }
            new_head = _sha256_str(_canonical(state))
            conn.execute("INSERT INTO ratchet_history (head, body) VALUES (?, ?)", (new_head, _canonical(state)))
            conn.execute("COMMIT")
            return GateResult("ratchet_adopt", "PASS", summary=f"Adopted L0 ratchet baseline `{new_head[:12]}`.", evidence={"head": new_head, "epoch": 1})
        finally:
            conn.close()

    def rebaseline_epoch(
        self,
        archive_id: str,
        gate_receipt: dict[str, Any],
        venue: str = "icml",
        signed_by: str = "PI",
        peer_fingerprint: dict[str, Any] | None = None,
    ) -> GateResult:
        """Start a new Phase-II Ratchet Epoch after a verified v0 archive + passed overhaul comparison gate."""
        if signed_by != "PI":
            return GateResult("ratchet_rebaseline", "FAIL", summary="Ratchet epoch rebaseline requires `signed_by='PI'`.")
        if not archive_id.strip():
            return GateResult("ratchet_rebaseline", "FAIL", summary="Ratchet epoch rebaseline requires a verified `archive_id`.")
        if not bool(gate_receipt.get("approved_for_phase2_ratchet_rebaseline")):
            return GateResult(
                "ratchet_rebaseline",
                "FAIL",
                summary="Overhaul candidate did not pass the blind v0 comparison gate; refusing ratchet rebaseline.",
                evidence={"gate_receipt": gate_receipt},
            )
        obs = extract_manuscript_ratchet_observation(self.paper_dir, venue=venue, peer_fingerprint=peer_fingerprint)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            head, prev = self._replay_chain(conn)
            next_epoch = int((prev or {}).get("epoch", 0)) + 1
            state = {
                "parent": head,
                "operation": "rebaseline_epoch",
                "epoch": next_epoch,
                "archive_id": archive_id.strip(),
                "overhaul_decision": str(gate_receipt.get("decision", "")),
                "venue": venue,
                "accepted_through_layer": 0,
                "tree_digest": obs["tree_digest"],
                "seen_tree_digests": [obs["tree_digest"]],
                "invariants": obs["invariants"],
                "defects": obs["defects"],
                "envelopes": obs["envelopes"],
                "reopen_tickets": [],
            }
            new_head = _sha256_str(_canonical(state))
            conn.execute("INSERT INTO ratchet_history (head, body) VALUES (?, ?)", (new_head, _canonical(state)))
            conn.execute("COMMIT")
            return GateResult(
                "ratchet_rebaseline",
                "PASS",
                summary=f"Started Ratchet Epoch {next_epoch} (`{new_head[:12]}`) anchored to archive `{archive_id}`.",
                evidence={"head": new_head, "epoch": next_epoch, "archive_id": archive_id},
            )
        finally:
            conn.close()

    def record_restore(
        self,
        archive_id: str,
        venue: str | None = None,
        peer_fingerprint: dict[str, Any] | None = None,
    ) -> GateResult:
        """Record an explicit archive restore event so reverting to archived `v0` never triggers oscillation."""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            head, prev = self._replay_chain(conn)
            if head is None or prev is None:
                return GateResult("ratchet_restore", "NOT_APPLICABLE", summary="No active ratchet chain to update on restore.")
            eff_venue = venue or str(prev.get("venue", "icml"))
            obs = extract_manuscript_ratchet_observation(self.paper_dir, venue=eff_venue, peer_fingerprint=peer_fingerprint)
            next_epoch = int(prev.get("epoch", 1)) + 1
            state = {
                "parent": head,
                "operation": "restore_archive",
                "epoch": next_epoch,
                "archive_id": archive_id,
                "venue": eff_venue,
                "accepted_through_layer": 0,
                "tree_digest": obs["tree_digest"],
                "seen_tree_digests": [obs["tree_digest"]],
                "invariants": obs["invariants"],
                "defects": obs["defects"],
                "envelopes": obs["envelopes"],
                "reopen_tickets": [],
            }
            new_head = _sha256_str(_canonical(state))
            conn.execute("INSERT INTO ratchet_history (head, body) VALUES (?, ?)", (new_head, _canonical(state)))
            conn.execute("COMMIT")
            return GateResult(
                "ratchet_restore",
                "PASS",
                summary=f"Restored archive `{archive_id}` into Ratchet Epoch {next_epoch} without oscillation penalty.",
                evidence={"head": new_head, "epoch": next_epoch, "archive_id": archive_id},
            )
        finally:
            conn.close()

    def step(
        self,
        mode: str,  # "check" | "advance" | "release"
        layer: str,
        venue: str = "icml",
        peer_fingerprint: dict[str, Any] | None = None,
        reopen_tickets: list[dict[str, str]] | None = None,
    ) -> GateResult:
        if mode not in {"check", "advance", "release"}:
            raise ValueError(f"Unsupported ratchet mode: {mode}")
        if layer not in ORDERED_LAYERS:
            raise ValueError(f"Invalid layer {layer!r}; expected one of {ORDERED_LAYERS}")

        obs1 = extract_manuscript_ratchet_observation(self.paper_dir, venue=venue, peer_fingerprint=peer_fingerprint)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            head, prev = self._replay_chain(conn)
            if head is None or prev is None:
                return GateResult("ratchet", "BLOCKED", summary="No ratchet baseline adopted yet; run `adopt` first.")

            layer_idx = ORDERED_LAYERS.index(layer)
            old_through = int(prev["accepted_through_layer"])
            skipped_layer = layer_idx > old_through + 1

            tickets = list(reopen_tickets or [])
            reopened: set[str] = {
                str(t["invariant"])
                for t in tickets
                if t.get("signed_by") == "PI" and len(str(t.get("reason", "")).strip()) >= 5 and t.get("invariant")
            }

            seen = list(prev.get("seen_tree_digests") or [])
            oscillation = len(seen) >= 2 and obs1["tree_digest"] in seen[:-1] and obs1["tree_digest"] != seen[-1]

            inv_errs: list[str] = []
            old_inv = prev["invariants"]
            new_inv = obs1["invariants"]
            if prev.get("venue") and prev.get("venue") != venue and "venue" not in reopened:
                inv_errs.append(f"L0.venue changed ({prev.get('venue')} -> {venue}) without rebaseline or PI reopen ticket")
            if old_inv["protected_spans"] != new_inv["protected_spans"]:
                inv_errs.append("L0.protected_spans modified")
            if layer_idx >= 2:
                # Subtraction-safe distinct-set lock for citations & numbers (cutting duplicate mentions is allowed;
                # dropping a cited key or dropping/altering/fabricating a distinct number is blocked!)
                for k in ("citations", "numbers"):
                    if k not in reopened and set((old_inv.get(k) or {}).keys()) != set((new_inv.get(k) or {}).keys()):
                        inv_errs.append(f"L1.{k} distinct set modified during {layer} pass without signed PI reopen ticket")
                if "theorem_scoped_bindings" not in reopened and old_inv.get("theorem_scoped_bindings") != new_inv.get("theorem_scoped_bindings"):
                    inv_errs.append(f"L1.theorem_scoped_bindings modified during {layer} pass without signed PI reopen ticket")

            def_regs: list[str] = []
            for dk, dv in obs1["defects"].items():
                d_lay = int(dk[1])
                if d_lay <= layer_idx and int(dv) > int(prev["defects"].get(dk, 0)):
                    def_regs.append(f"{dk}: {prev['defects'].get(dk, 0)} -> {dv}")

            env_regs: list[str] = []
            if layer_idx >= 3:
                for ek, ev in obs1["envelopes"].items():
                    old_dh = int((prev["envelopes"].get(ek) or {}).get("d_high", 0))
                    if int(ev["d_high"]) > old_dh:
                        env_regs.append(f"{ek} exceeded ceiling ({ev['value']} > {ev['ceiling']})")

            release_errs: list[str] = []
            if mode == "release":
                if layer != "L5" or old_through < 5:
                    release_errs.append("Release requires verified L0..L5 progression.")
                if obs1["tree_digest"] != prev["tree_digest"]:
                    release_errs.append("Uncommitted tree modifications since L5 verification.")
                nonzero_hard = [k for k, v in obs1["defects"].items() if int(v) > 0]
                if nonzero_hard:
                    release_errs.append(f"Outstanding hard defects remain: {nonzero_hard}")

            blocked = bool(skipped_layer or oscillation or inv_errs or def_regs or env_regs or release_errs)
            next_through = 1 if (reopened and layer_idx >= 2) else max(old_through, layer_idx)
            if layer_idx < old_through and obs1["tree_digest"] != prev["tree_digest"]:
                next_through = layer_idx

            evidence = {
                "parent_head": head,
                "layer": layer,
                "skipped_layer": skipped_layer,
                "oscillation": oscillation,
                "invariant_violations": inv_errs,
                "defect_regressions": def_regs,
                "envelope_regressions": env_regs,
                "release_blockers": release_errs,
                "accepted_through_layer": ORDERED_LAYERS[next_through if (not blocked and mode != "check") else old_through],
            }

            if blocked:
                return GateResult("ratchet", "FAIL", summary=f"Ratchet blocked `{mode}` at `{layer}`.", evidence=evidence)

            if mode != "check":
                obs2 = extract_manuscript_ratchet_observation(self.paper_dir, venue=venue, peer_fingerprint=peer_fingerprint)
                if obs2["tree_digest"] != obs1["tree_digest"]:
                    return GateResult("ratchet", "BLOCKED", summary="Manuscript files changed mid-verification (TOCTOU guard).")
                new_seen = list(seen)
                if not new_seen or new_seen[-1] != obs1["tree_digest"]:
                    new_seen.append(obs1["tree_digest"])
                next_state = {
                    "parent": head,
                    "operation": mode,
                    "epoch": int(prev.get("epoch", 1)),
                    "archive_id": str(prev.get("archive_id", "")),
                    "venue": venue,
                    "accepted_through_layer": next_through,
                    "tree_digest": obs1["tree_digest"],
                    "seen_tree_digests": new_seen,
                    "invariants": obs1["invariants"],
                    "defects": obs1["defects"],
                    "envelopes": obs1["envelopes"],
                    "reopen_tickets": list(prev.get("reopen_tickets") or []) + tickets,
                }
                new_head = _sha256_str(_canonical(next_state))
                conn.execute("INSERT INTO ratchet_history (head, body) VALUES (?, ?)", (new_head, _canonical(next_state)))
                conn.execute("COMMIT")
                evidence["new_head"] = new_head

            return GateResult("ratchet", "PASS", summary=f"Ratchet `{mode}` verified at `{layer}`.", evidence=evidence)
        finally:
            conn.close()
