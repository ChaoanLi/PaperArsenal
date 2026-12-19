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

from foundry.gates import GateResult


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


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> GateResult:
    """Extract text from PDF via optional PyMuPDF (`fitz`); counts genuine text characters excluding page tags."""
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError:
        return GateResult(
            gate_name="pdf_text_extraction",
            status="UNAVAILABLE",
            summary="PyMuPDF (`fitz`) is not installed; install optional PDF extra or ingest arXiv TeX source.",
            remediation="Run `pip install pymupdf` or supply `.tex`/`.txt` full text into the vault.",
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

    def fetch_remote_fulltext(
        self,
        cite_key: str,
        arxiv_id: str = "",
        doi: str = "",
        contact_email: str = "",
        timeout: float = 12.0,
    ) -> GateResult:
        """Acquisition waterfall: arXiv e-print -> HTTPS OpenAlex OA PDF -> `rf-inbox`."""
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
        return self.mark_paywalled_inbox_required(cite_key, arxiv_id or doi or cite_key)

    def get_fulltext(self, cite_key: str) -> str | None:
        idx = self._load_index()
        rec = idx.get("works", {}).get(cite_key)
        if not rec or rec.get("status") != "FULLTEXT_VERIFIED_IN_VAULT":
            return None
        p = Path(rec["extracted_path"])
        return p.read_text(encoding="utf-8") if p.is_file() else None

    def audit_release_coverage(self, cited_keys: list[str]) -> GateResult:
        """Hard Integrity Gate: verify index status AND physical extracted file existence + SHA-256."""
        idx = self._load_index().get("works", {})
        missing: list[str] = []
        for k in sorted(set(cited_keys)):
            rec = idx.get(k, {})
            if rec.get("status") != "FULLTEXT_VERIFIED_IN_VAULT":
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
                evidence={"missing_fulltext_keys": missing},
                remediation="Run `foundry cite fetch` or drop paywalled PDFs into `vault/rf-inbox/`.",
            )
        return GateResult(
            gate_name="citation_fulltext_coverage",
            status="PASS",
            summary=f"100% full-text coverage verified across {len(set(cited_keys))} cited work(s).",
        )
