"""Evidence-preservation and epistemic-qualifier comparison engine (--compare mode).

Separates:
1. Source & structural integrity (protected text slices, track-change annotations, input file sequence).
2. Inventory & binding parity (citations, labels, cross-references, normalized math tokens,
   display-equation order, numeric literals, prose result-number order, table row bindings,
   theorem environments, macro definitions with bodies, and logical/quantifier qualifiers).
3. Advisory semantic review diffs (rhetorical hedge/modal shifts such as 'proves' -> 'indicates').

Supports declared deltas (--declared-deltas JSON) from approved paper-workbench proposals.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .craft_layers import extract_theorem_scoped_bindings
from .lexer import LexedDocument


@dataclass
class InventoryDiff:
    name: str
    removed: dict[str, int]
    added: dict[str, int]
    advisory: bool = False

    @property
    def changed(self) -> bool:
        return bool(self.removed or self.added)


@dataclass
class EvidenceComparison:
    diffs: list[InventoryDiff] = field(default_factory=list)
    review_diffs: list[InventoryDiff] = field(default_factory=list)
    protected_modified: bool = False
    input_order_changed: bool = False
    display_math_order_changed: bool = False
    result_number_order_changed: bool = False
    format_mismatch: bool = False
    unfollowed_inputs_warning: bool = False
    unresolved_before: list[str] = field(default_factory=list)
    unresolved_after: list[str] = field(default_factory=list)

    @property
    def has_integrity_changes(self) -> bool:
        return (
            self.format_mismatch
            or self.protected_modified
            or self.input_order_changed
            or self.display_math_order_changed
            or self.result_number_order_changed
            or bool(self.unresolved_before or self.unresolved_after)
            or any(d.changed for d in self.diffs)
        )


def _merge_counter(docs: list[LexedDocument], attr: str) -> Counter:
    total: Counter = Counter()
    for d in docs:
        total.update(getattr(d, attr))
    return total


def _apply_declared_delta(before: Counter, delta_spec: dict | None) -> Counter:
    if not delta_spec:
        return before
    adjusted = Counter(before)
    rem = delta_spec.get("-", delta_spec.get("removed", []))
    add = delta_spec.get("+", delta_spec.get("added", []))
    if isinstance(rem, dict):
        for k, v in rem.items():
            adjusted[str(k)] -= int(v)
    elif isinstance(rem, list):
        for k in rem:
            adjusted[str(k)] -= 1
    if isinstance(add, dict):
        for k, v in add.items():
            adjusted[str(k)] += int(v)
    elif isinstance(add, list):
        for k in add:
            adjusted[str(k)] += 1
    return +adjusted  # drop zero/negative counts cleanly


def _diff_counter(name: str, before: Counter, after: Counter, advisory: bool = False) -> InventoryDiff:
    return InventoryDiff(
        name=name,
        removed=dict(sorted((before - after).items())),
        added=dict(sorted((after - before).items())),
        advisory=advisory,
    )


def compare_documents(
    before_docs: list[LexedDocument],
    after_docs: list[LexedDocument],
    unresolved_before: list[str] | None = None,
    unresolved_after: list[str] | None = None,
    declared_deltas: dict | None = None,
) -> EvidenceComparison:
    res = EvidenceComparison(
        unresolved_before=list(unresolved_before or []),
        unresolved_after=list(unresolved_after or []),
    )
    if not before_docs or not after_docs:
        return res

    if before_docs[0].is_tex != after_docs[0].is_tex:
        res.format_mismatch = True

    deltas = declared_deltas or {}

    checks = [
        ("citations", "cite_counts"),
        ("labels", "label_counts"),
        ("cross_references", "ref_counts"),
        ("math_expressions", "math_counts"),
        ("numeric_literals", "number_counts"),
        ("table_row_bindings", "table_row_counts"),
        ("theorem_environments", "env_counts"),
        ("macro_definitions", "macro_defs"),
        ("logical_qualifiers", "logical_qualifier_counts"),
    ]
    diff_map: dict[str, InventoryDiff] = {}
    for label, attr in checks:
        b_cnt = _apply_declared_delta(_merge_counter(before_docs, attr), deltas.get(label))
        a_cnt = _merge_counter(after_docs, attr)
        d_obj = _diff_counter(label, b_cnt, a_cnt, advisory=False)
        res.diffs.append(d_obj)
        diff_map[label] = d_obj

    # Per-theorem scoped quantifier/relation/constant parity (catches swapping 'for all' and 'for some' between two theorems!)
    if before_docs[0].is_tex and after_docs[0].is_tex and not deltas.get("allow_theorem_rebind"):
        b_tscope = _apply_declared_delta(
            extract_theorem_scoped_bindings([d.raw for d in before_docs]),
            deltas.get("theorem_scoped_bindings"),
        )
        a_tscope = extract_theorem_scoped_bindings([d.raw for d in after_docs])
        t_diff = _diff_counter("theorem_scoped_bindings", b_tscope, a_tscope, advisory=False)
        res.diffs.append(t_diff)
        diff_map["theorem_scoped_bindings"] = t_diff

    # Positional order checks when multiset parity holds (detects row reversals and method-score swaps!)
    if not diff_map["math_expressions"].changed and not deltas.get("allow_math_reorder"):
        b_mseq = [x for d in before_docs for x in d.display_math_sequence]
        a_mseq = [x for d in after_docs for x in d.display_math_sequence]
        if b_mseq != a_mseq:
            res.display_math_order_changed = True

    if not diff_map["numeric_literals"].changed and not deltas.get("allow_numeric_reorder"):
        b_nseq = [x for d in before_docs for x in d.result_number_sequence]
        a_nseq = [x for d in after_docs for x in d.result_number_sequence]
        num_delta = deltas.get("numeric_literals") or {}
        rem_list = list(num_delta.get("-", num_delta.get("removed", [])) or [])
        add_list = list(num_delta.get("+", num_delta.get("added", [])) or [])
        if isinstance(rem_list, list) and isinstance(add_list, list) and len(rem_list) == len(add_list) and rem_list:
            adj_b = list(b_nseq)
            for r_tok, a_tok in zip(rem_list, add_list):
                if str(r_tok) in adj_b:
                    adj_b[adj_b.index(str(r_tok))] = str(a_tok)
            b_nseq = adj_b
        if b_nseq != a_nseq:
            res.result_number_order_changed = True

    # Advisory hedge shifts (shown for human review without blocking legitimate 'proves' -> 'indicates' fixes)
    b_hedge = _merge_counter(before_docs, "hedge_counts")
    a_hedge = _merge_counter(after_docs, "hedge_counts")
    res.review_diffs.append(_diff_counter("hedge_shifts", b_hedge, a_hedge, advisory=True))

    b_prot = [s for d in before_docs for s in d.protected_slices]
    a_prot = [s for d in after_docs for s in d.protected_slices]
    if b_prot != a_prot:
        res.protected_modified = True

    b_inputs = [t for d in before_docs for t, _ in d.input_targets]
    a_inputs = [t for d in after_docs for t, _ in d.input_targets]
    if b_inputs != a_inputs:
        res.input_order_changed = True

    if (b_inputs or a_inputs) and len(before_docs) == 1 and len(after_docs) == 1:
        res.unfollowed_inputs_warning = True

    return res
