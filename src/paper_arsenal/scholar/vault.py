"""SHA-256 deduplicated full-text literature vault, bounded decompression, and text normalizer."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import tarfile
import unicodedata
import urllib.parse
import urllib.request
import zlib
from typing import Any

from paper_arsenal.gates import GateResult


def normalize_scholarly_text(text: str) -> str:
    """NFKC-fold ligatures (`ﬁ`->`fi`), strip soft hyphens, heal line-break hyphenations, and collapse whitespace."""
    folded = unicodedata.normalize("NFKC", text)
    folded = folded.replace("\u00ad", "").replace("~", " ").replace("``", '"').replace("''", '"')
    folded = re.sub(r"([A-Za-z])-\s*\r?\n\s*([a-z])", r"\1\2", folded)
    return " ".join(folded.split())


def unpack_arxiv_eprint_bytes(raw_bytes: bytes, max_bytes: int = 25 * 1024 * 1024) -> str:
    """Bounded-memory extraction of `.tex` source from a `.tar.gz` bundle or single gzipped `.tex` e-print."""
    if raw_bytes.startswith(b"%PDF"):
        raise ValueError("E-print payload is a PDF binary; route through PDF extraction instead.")

    # 1. Try tar archive with cumulative member & byte ceilings
    try:
        with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:*") as tf:
            tex_chunks: list[str] = []
            total_read = 0
            member_count = 0
            for member in tf:
                member_count += 1
                if member_count > 500:
                    raise ValueError("arXiv tar archive exceeds 500-member safety ceiling.")
                if not member.isfile() or not member.name.lower().endswith(".tex"):
                    continue
                if member.size > max_bytes or (total_read + member.size) > max_bytes:
                    raise ValueError("arXiv e-print exceeds safety decompression cap.")
                f_obj = tf.extractfile(member)
                if f_obj is not None:
                    data = f_obj.read(max_bytes - total_read + 1)
                    if len(data) > max_bytes - total_read:
                        raise ValueError("arXiv member exceeded declared size limit.")
                    total_read += len(data)
                    tex_chunks.append(f"% --- FILE: {member.name} ---\n" + data.decode("utf-8", errors="replace"))
            if tex_chunks:
                return "\n\n".join(tex_chunks)
    except (tarfile.TarError, EOFError):
        pass

    # 2. Bounded streaming gzip decompression (`max_length` prevents gzip bombs!)
    if raw_bytes[:2] == b"\x1f\x8b":
        decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out_bytes = decomp.decompress(raw_bytes, max_bytes + 1)
        if len(out_bytes) > max_bytes or decomp.unconsumed_tail:
            raise ValueError("Gzipped e-print exceeds safety decompression cap.")
        return out_bytes.decode("utf-8", errors="replace")

    return raw_bytes.decode("utf-8", errors="replace")


def _extract_pdf_text_stdlib_fallback(pdf_bytes: bytes) -> str:
    """Zero-dependency stdlib fallback extracting text literals and `/FlateDecode` streams from standard PDFs."""
    chunks: list[bytes] = [pdf_bytes[:32768]]
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, flags=re.S):
        payload = m.group(1)
        if len(payload) > 8 * 1024 * 1024:
            continue
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                dec = zlib.decompress(payload, wbits, 8 * 1024 * 1024)
                chunks.append(dec)
                break
            except zlib.error:
                continue
        else:
            chunks.append(payload[:65536])
    pieces: list[str] = []
    for blob in chunks:
        for lit in re.finditer(rb"\((?:\\.|[^\\()])+\)", blob):
            raw = lit.group(0)[1:-1]
            raw = raw.replace(rb"\(", b"(").replace(rb"\)", b")").replace(rb"\n", b"\n").replace(rb"\r", b" ")
            txt = raw.decode("latin-1", errors="ignore")
            if re.search(r"[A-Za-z0-9]{2,}", txt):
                pieces.append(txt)
    joined = " ".join(pieces)
    return re.sub(r"\s+", " ", joined).strip()


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> GateResult:
    """Extract text from PDF via optional PyMuPDF (`fitz`) with a zero-dependency stdlib PDF stream fallback."""
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError:
        fallback_txt = _extract_pdf_text_stdlib_fallback(pdf_bytes)
        if len(fallback_txt) >= 80:
            return GateResult(
                gate_name="pdf_text_extraction",
                status="PASS",
                summary=f"Extracted PDF text via zero-dependency stdlib stream parser ({len(fallback_txt)} chars).",
                evidence={"full_text": f"[PAGE 1]\n{fallback_txt}", "page_count": 1, "backend": "stdlib_pdf"},
            )
        return GateResult(
            gate_name="pdf_text_extraction",
            status="UNAVAILABLE",
            summary="PyMuPDF (`fitz`) is not installed and stdlib PDF parser found <80 chars; install `pymupdf` or supply `.tex`/`.txt`.",
            remediation="Run `pip install pymupdf` or drop a text-selectable PDF / `.tex` into `pdf_inbox/`.",
        )

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    raw_pages: list[str] = [page.get_text("text") for page in doc]
    doc.close()

    genuine_char_count = sum(len(p.strip()) for p in raw_pages)
    if genuine_char_count < 80:
        return GateResult(
            gate_name="pdf_text_extraction",
            status="BLOCKED",
            summary="PDF contains <80 characters of extractable text (likely a scanned image PDF needing OCR).",
            remediation="Run OCR (`ocrmypdf`) or drop an OCR-processed text file into `vault/rf-inbox/`.",
        )
    tagged = "\n".join(f"[PAGE {i}]\n{txt}" for i, txt in enumerate(raw_pages, start=1)).strip()
    return GateResult(
        gate_name="pdf_text_extraction",
        status="PASS",
        summary=f"Extracted {len(raw_pages)} PDF page(s) ({genuine_char_count} chars).",
        evidence={"full_text": tagged, "page_count": len(raw_pages)},
    )


class ScholarVault:
    """Cross-project SHA-256 deduplicated full-text vault + `rf-inbox` for paywalled works."""

    def __init__(self, vault_dir: Path) -> None:
        self.vault_dir = vault_dir
        self.objects_dir = vault_dir / "objects" / "sha256"
        self.extracted_dir = vault_dir / "extracted"
        self.inbox_dir = vault_dir / "rf-inbox"
        self.index_path = vault_dir / "vault_index.json"
        for d in (self.objects_dir, self.extracted_dir, self.inbox_dir):
            d.mkdir(parents=True, exist_ok=True)

    def _load_index(self) -> dict[str, Any]:
        if self.index_path.is_file():
            return json.loads(self.index_path.read_text(encoding="utf-8"))
        return {"works": {}}

    def _save_index(self, idx_data: dict[str, Any]) -> None:
        tmp_p = self.index_path.with_name(f".tmp_vault_idx_{os.getpid()}.json")
        tmp_p.write_text(json.dumps(idx_data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(str(tmp_p), str(self.index_path))

    def ingest_local_fulltext(
        self,
        cite_key: str,
        raw_bytes: bytes,
        fmt: str = "tex",
        version_tag: str = "published",
    ) -> GateResult:
        """Store raw bytes by SHA-256, validate non-HTML substantive content, and extract normalized full text."""
        if not raw_bytes:
            return GateResult("vault_ingest", "FAIL", summary=f"Empty payload for `{cite_key}`.")

        actual_fmt = "pdf" if raw_bytes.startswith(b"%PDF") else fmt
        if actual_fmt == "pdf":
            ext_gate = extract_text_from_pdf_bytes(raw_bytes)
            if ext_gate.status != "PASS":
                return ext_gate
            full_text = str(ext_gate.evidence["full_text"])
        elif actual_fmt == "eprint":
            try:
                full_text = unpack_arxiv_eprint_bytes(raw_bytes)
            except ValueError as exc:
                return GateResult("vault_ingest", "FAIL", summary=str(exc))
        else:
            full_text = raw_bytes.decode("utf-8", errors="replace")

        head_low = full_text.lstrip()[:200].lower()
        if head_low.startswith("<!doctype html") or head_low.startswith("<html") or len(full_text.strip()) < 40:
            return GateResult(
                "vault_ingest",
                "BLOCKED",
                summary=f"Rejected HTML error page or <40-char stub for `{cite_key}`.",
            )

        sha = hashlib.sha256(raw_bytes).hexdigest()
        obj_path = self.objects_dir / sha[:2] / sha
        obj_path.parent.mkdir(parents=True, exist_ok=True)
        if not obj_path.exists():
            obj_path.write_bytes(raw_bytes)

        txt_path = self.extracted_dir / f"{sha}.txt"
        txt_path.write_text(full_text, encoding="utf-8")
        txt_sha = hashlib.sha256(txt_path.read_bytes()).hexdigest()

        idx = self._load_index()
        idx["works"][cite_key] = {
            "cite_key": cite_key,
            "sha256": sha,
            "extracted_sha256": txt_sha,
            "format": actual_fmt,
            "version_tag": version_tag,
            "status": "FULLTEXT_VERIFIED_IN_VAULT",
            "extracted_path": str(txt_path),
        }
        self._save_index(idx)
        return GateResult(
            gate_name="vault_ingest",
            status="PASS",
            summary=f"Ingested `{cite_key}` ({actual_fmt}, sha256={sha[:12]}).",
            evidence=idx["works"][cite_key],
        )

    def mark_paywalled_inbox_required(self, cite_key: str, identifier: str) -> GateResult:
        """Record `FULLTEXT_REQUIRED` without overwriting an already-verified full-text entry."""
        idx = self._load_index()
        existing = idx.get("works", {}).get(cite_key, {})
        if existing.get("status") == "FULLTEXT_VERIFIED_IN_VAULT":
            return GateResult(
                gate_name="vault_acquisition",
                status="PASS",
                summary=f"`{cite_key}` already has verified full text in vault.",
                evidence=existing,
            )
        idx["works"][cite_key] = {
            "cite_key": cite_key,
            "identifier": identifier,
            "status": "FULLTEXT_REQUIRED",
            "inbox_drop_path": str(self.inbox_dir / f"{cite_key}.pdf"),
        }
        self._save_index(idx)
        return GateResult(
            gate_name="vault_acquisition",
            status="BLOCKED",
            summary=f"No open-access full text found for `{cite_key}` ({identifier}); marked `FULLTEXT_REQUIRED`.",
            evidence=idx["works"][cite_key],
            remediation=f"Download PDF via institutional access and drop it at `{self.inbox_dir / (cite_key + '.pdf')}`.",
        )

    def mark_provisional_paywalled(
        self,
        cite_key: str,
        identifier: str,
        *,
        project_dir: Path | None = None,
    ) -> GateResult:
        """Non-blocking paywall handler: accept provisional metadata/AI understanding now and await author drag-and-drop into `pdf_inbox/`."""
        idx = self._load_index()
        existing = idx.get("works", {}).get(cite_key, {})
        if existing.get("status") == "FULLTEXT_VERIFIED_IN_VAULT":
            return GateResult(
                gate_name="vault_acquisition",
                status="PASS",
                summary=f"`{cite_key}` already has verified full text in vault.",
                evidence=existing,
            )
        drop_dir = (project_dir.resolve() / "pdf_inbox") if project_dir is not None else self.inbox_dir
        drop_dir.mkdir(parents=True, exist_ok=True)
        idx["works"][cite_key] = {
            "cite_key": cite_key,
            "identifier": identifier,
            "status": "PROVISIONAL_METADATA",
            "provisional_ai_accepted": True,
            "inbox_drop_dir": str(drop_dir),
        }
        self._save_index(idx)
        return GateResult(
            gate_name="vault_acquisition",
            status="PASS",
            summary=(
                f"No open-access PDF for `{cite_key}` ({identifier}); recorded `PROVISIONAL_METADATA` and continuing non-blockingly. "
                f"Drop the PDF anytime into `{drop_dir}` (no filename rename needed)."
            ),
            evidence=idx["works"][cite_key],
        )

    def fetch_remote_fulltext(
        self,
        cite_key: str,
        arxiv_id: str = "",
        doi: str = "",
        contact_email: str = "",
        timeout: float = 12.0,
        *,
        non_blocking_paywall: bool = True,
        project_dir: Path | None = None,
    ) -> GateResult:
        """Acquisition waterfall: arXiv e-print -> HTTPS OpenAlex OA PDF -> non-blocking `pdf_inbox/` (`PROVISIONAL_METADATA`)."""
        ua = f"research-foundry/0.2 ({'mailto:' + contact_email if contact_email else 'academic-research-tool'})"
        network_failed = False

        if arxiv_id:
            clean_id = arxiv_id.replace("arXiv:", "").strip()
            eprint_url = f"https://arxiv.org/e-print/{urllib.parse.quote(clean_id)}"
            try:
                req = urllib.request.Request(eprint_url, headers={"User-Agent": ua})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read(26 * 1024 * 1024)
                res = self.ingest_local_fulltext(cite_key, raw, fmt="eprint", version_tag=f"arxiv:{clean_id}")
                if res.status == "PASS":
                    return res
            except OSError:
                network_failed = True

        if doi:
            clean_doi = doi.replace("https://doi.org/", "").strip()
            oa_url = f"https://api.openalex.org/works/https://doi.org/{urllib.parse.quote(clean_doi)}"
            try:
                req = urllib.request.Request(oa_url, headers={"User-Agent": ua})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    meta = json.loads(resp.read().decode("utf-8"))
                pdf_url = str((meta.get("open_access") or {}).get("oa_url") or "")
                if pdf_url.startswith("https://"):
                    p_req = urllib.request.Request(pdf_url, headers={"User-Agent": ua})
                    with urllib.request.urlopen(p_req, timeout=timeout) as p_resp:
                        pdf_bytes = p_resp.read(26 * 1024 * 1024)
                    if pdf_bytes.startswith(b"%PDF"):
                        return self.ingest_local_fulltext(cite_key, pdf_bytes, fmt="pdf", version_tag=f"doi:{clean_doi}")
            except OSError:
                network_failed = True

        if network_failed:
            return GateResult(
                gate_name="vault_acquisition",
                status="UNAVAILABLE",
                summary=f"Network unreachable while fetching `{cite_key}` (compute node may lack egress).",
                remediation="Run `foundry cite fetch` from a login/egress node.",
            )
        if non_blocking_paywall:
            return self.mark_provisional_paywalled(cite_key, arxiv_id or doi or cite_key, project_dir=project_dir)
        return self.mark_paywalled_inbox_required(cite_key, arxiv_id or doi or cite_key)

    def ingest_pdf_inbox(
        self,
        project_dir: Path | None = None,
        *,
        bib_text: str = "",
    ) -> dict[str, Any]:
        """Auto-match & ingest author-dropped PDFs/TeX from `<project_dir>/pdf_inbox/` without requiring filename renaming."""
        from paper_arsenal.scholar.citations import parse_bibtex_entries

        bib_entries = parse_bibtex_entries(bib_text) if bib_text.strip() else []
        by_key = {e["key"]: e for e in bib_entries if e.get("key")}
        by_doi: dict[str, str] = {}
        title_tokens_by_key: dict[str, set[str]] = {}
        stop = {"with", "from", "that", "this", "into", "over", "under", "using", "based", "toward", "towards", "study", "analysis"}
        for e in bib_entries:
            k = e.get("key", "").strip()
            if not k:
                continue
            d_raw = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", e.get("doi", "").strip(), flags=re.I).lower().rstrip(".")
            if d_raw:
                by_doi[d_raw] = k
            t_clean = re.sub(r"[{}]", "", e.get("title", ""))
            toks = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]{3,}", t_clean) if w.lower() not in stop}
            if len(toks) >= 2:
                title_tokens_by_key[k] = toks

        idx = self._load_index().get("works", {})
        for k_idx, rec in idx.items():
            ident = str(rec.get("identifier", "")).strip()
            d_idx = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", ident, flags=re.I).lower().rstrip(".")
            if d_idx.startswith("10.") and d_idx not in by_doi:
                by_doi[d_idx] = k_idx

        scan_dirs: list[Path] = []
        if project_dir is not None:
            p_inbox = project_dir.resolve() / "pdf_inbox"
            if p_inbox.is_dir():
                scan_dirs.append(p_inbox)
        if self.inbox_dir.is_dir() and self.inbox_dir not in scan_dirs:
            scan_dirs.append(self.inbox_dir)

        ingested: list[dict[str, str]] = []
        unmatched: list[str] = []
        for s_dir in scan_dirs:
            for fp in sorted(s_dir.iterdir()):
                if fp.is_symlink() or not fp.is_file() or fp.suffix.lower() not in {".pdf", ".tex", ".txt"}:
                    continue
                raw = fp.read_bytes()
                if not raw:
                    continue
                fmt = "pdf" if raw.startswith(b"%PDF") else "tex"
                if fmt == "pdf":
                    ext = extract_text_from_pdf_bytes(raw)
                    text_head = str((ext.evidence or {}).get("full_text", ""))[:8000] if ext.status == "PASS" else ""
                else:
                    text_head = raw.decode("utf-8", errors="ignore")[:8000]

                matched_key = ""
                match_reason = ""
                stem = fp.stem.strip()
                if stem in by_key or stem in idx:
                    matched_key = stem
                    match_reason = "filename_key"
                if not matched_key and by_doi:
                    doi_search_blob = (text_head + "\n" + raw[:32768].decode("latin-1", errors="ignore")).lower()
                    for cand_doi in re.findall(r"10\.\d{4,9}/[^\s\"<>\]\)\}]+", doi_search_blob):
                        norm_d = cand_doi.rstrip(".,;:)]}").lower()
                        if norm_d in by_doi:
                            matched_key = by_doi[norm_d]
                            match_reason = f"doi:{norm_d}"
                            break
                if not matched_key and title_tokens_by_key and text_head:
                    head_words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]{3,}", normalize_scholarly_text(text_head))}
                    best_k, best_ratio, best_hits = "", 0.0, 0
                    for k_cand, t_toks in title_tokens_by_key.items():
                        hits = len(t_toks & head_words)
                        ratio = hits / max(len(t_toks), 1)
                        if ratio >= 0.75 and hits >= 2 and (ratio > best_ratio or (ratio == best_ratio and hits > best_hits)):
                            best_k, best_ratio, best_hits = k_cand, ratio, hits
                    if best_k:
                        matched_key = best_k
                        match_reason = f"title_overlap:{best_ratio:.2f}"

                if not matched_key:
                    unmatched.append(fp.name)
                    continue

                ing_res = self.ingest_local_fulltext(matched_key, raw, fmt=fmt, version_tag=f"inbox:{fp.name}")
                if ing_res.status == "PASS":
                    ingested.append({"file": fp.name, "cite_key": matched_key, "matched_by": match_reason})
                else:
                    unmatched.append(fp.name)

        return {
            "ingested_count": len(ingested),
            "ingested": ingested,
            "unmatched_files": unmatched,
            "scanned_dirs": [str(d) for d in scan_dirs],
        }

    def get_fulltext(self, cite_key: str) -> str | None:
        idx = self._load_index()
        rec = idx.get("works", {}).get(cite_key)
        if not rec or rec.get("status") != "FULLTEXT_VERIFIED_IN_VAULT":
            return None
        p = Path(rec["extracted_path"])
        return p.read_text(encoding="utf-8") if p.is_file() else None

    def audit_release_coverage(self, cited_keys: list[str], *, strict_submission: bool = True) -> GateResult:
        """Verify citation full-text coverage; allows `PROVISIONAL_METADATA` during active drafting (`strict_submission=False`)."""
        idx = self._load_index().get("works", {})
        missing: list[str] = []
        provisional: list[str] = []
        for k in sorted(set(cited_keys)):
            rec = idx.get(k, {})
            st = rec.get("status")
            if st == "PROVISIONAL_METADATA" and not strict_submission:
                provisional.append(k)
                continue
            if st != "FULLTEXT_VERIFIED_IN_VAULT":
                missing.append(k)
                continue
            ext_p = Path(rec.get("extracted_path", ""))
            if not ext_p.is_file() or ext_p.stat().st_size < 40:
                missing.append(k)
                continue
            exp_sha = rec.get("extracted_sha256", "")
            if exp_sha and hashlib.sha256(ext_p.read_bytes()).hexdigest() != exp_sha:
                missing.append(k)

        if missing:
            return GateResult(
                gate_name="citation_fulltext_coverage",
                status="BLOCKED",
                summary=f"{len(missing)} cited reference(s) lack verified full text in vault: {', '.join(missing[:10])}",
                evidence={"missing_fulltext_keys": missing, "provisional_metadata_keys": provisional},
                remediation="Drop paywalled PDFs (any filename) into `pdf_inbox/` or run `arsenal cite ingest-inbox`.",
            )
        if provisional:
            return GateResult(
                gate_name="citation_fulltext_coverage",
                status="PASS",
                summary=(
                    f"Draft coverage OK: {len(provisional)} paywalled reference(s) running on provisional metadata "
                    f"({', '.join(provisional[:8])}); drop PDFs into `pdf_inbox/` before `--strict-submission`."
                ),
                evidence={"provisional_metadata_keys": provisional},
            )
        return GateResult(
            gate_name="citation_fulltext_coverage",
            status="PASS",
            summary=f"100% full-text coverage verified across {len(set(cited_keys))} cited work(s).",
        )
