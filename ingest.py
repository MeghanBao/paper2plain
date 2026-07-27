"""Ingestion: pull a paper from arXiv (LaTeX source, PDF fallback) and code from
a GitHub repo, then narrow the repo down to the modules that actually matter.

Kept dependency-light: downloads via urllib (stdlib), git via subprocess. The
only LLM call here is the PDF-equation fallback and the module-selection ranker.
"""

from __future__ import annotations

import gzip
import io
import re
import subprocess
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import pipeline
import prompts
from pipeline import CodeUnit, Equation

# arXiv asks for a descriptive User-Agent; the default urllib UA gets 403'd.
_UA = {"User-Agent": "paper2plain/0.1 (https://github.com/MeghanBao/paper2plain)"}
_ARXIV_ID_RE = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")


@dataclass
class Paper:
    arxiv_id: str
    title: str
    equations: list[Equation]
    source: str  # "latex" | "pdf"


# ---------------------------------------------------------------------------
# arXiv
# ---------------------------------------------------------------------------

def parse_arxiv_id(url_or_id: str) -> str:
    m = _ARXIV_ID_RE.search(url_or_id)
    if not m:
        raise ValueError(f"could not find an arXiv id in {url_or_id!r}")
    return m.group(1) + (m.group(2) or "")


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _title_from_tex(tex: str) -> str:
    m = re.search(r"\\title(?:\[[^\]]*\])?\{(?P<t>.+?)\}", tex, re.DOTALL)
    if not m:
        return ""
    t = re.sub(r"\\(thanks|footnote)\{.*?\}", "", m.group("t"), flags=re.DOTALL)
    return re.sub(r"\s+", " ", re.sub(r"[{}\\]|\$", "", t)).strip()


def _concat_tex_from_tarball(blob: bytes) -> str:
    """arXiv e-print is usually a .tar.gz of the LaTeX sources; sometimes a single
    gzipped .tex. Return all .tex concatenated (main file heuristically first)."""
    try:
        tf = tarfile.open(fileobj=io.BytesIO(blob), mode="r:*")
    except tarfile.ReadError:
        # single gzipped tex, not a tarball
        return gzip.decompress(blob).decode("utf-8", "replace")

    texts: dict[str, str] = {}
    for m in tf.getmembers():
        if m.isfile() and m.name.endswith(".tex"):
            f = tf.extractfile(m)
            if f is not None:
                texts[m.name] = f.read().decode("utf-8", "replace")
    if not texts:
        return ""
    # put whichever file has \documentclass first, then the rest
    ordered = sorted(texts.items(), key=lambda kv: (0 if "\\documentclass" in kv[1] else 1, kv[0]))
    return "\n\n".join(t for _, t in ordered)


def fetch_arxiv(url_or_id: str, *, allow_pdf_fallback: bool = True) -> Paper:
    arxiv_id = parse_arxiv_id(url_or_id)
    try:
        blob = _get(f"https://arxiv.org/e-print/{arxiv_id}")
        tex = _concat_tex_from_tarball(blob)
    except Exception:
        tex = ""

    if tex.strip():
        eqs = pipeline.extract_equations(tex)
        if eqs:
            return Paper(arxiv_id, _title_from_tex(tex) or arxiv_id, eqs, "latex")

    if not allow_pdf_fallback:
        raise RuntimeError(f"no usable LaTeX equations found for {arxiv_id}")

    # Fallback: hand the PDF to Claude and let it transcribe the display equations.
    pdf = _get(f"https://arxiv.org/pdf/{arxiv_id}")
    eqs, title = _equations_from_pdf(pdf)
    return Paper(arxiv_id, title or arxiv_id, eqs, "pdf")


def _equations_from_pdf(pdf: bytes) -> tuple[list[Equation], str]:
    """PDF fallback — no LaTeX source available. Ask Claude to pull the key
    display equations (as LaTeX) with their surrounding context."""
    import base64

    from pydantic import BaseModel

    class PdfEq(BaseModel):
        latex: str
        context: str

    class PdfOut(BaseModel):
        title: str
        equations: list[PdfEq]

    client = pipeline._client()
    resp = client.messages.parse(
        model=pipeline.MODEL_REASON,
        max_tokens=8000,
        thinking={"type": "adaptive"},
        system=prompts.PDF_EQ_SYSTEM,
        messages=[{
            "role": "user",
            "content": [
                {"type": "document", "source": {
                    "type": "base64", "media_type": "application/pdf",
                    "data": base64.standard_b64encode(pdf).decode(),
                }},
                {"type": "text", "text": "Extract the paper title and its key display equations."},
            ],
        }],
        output_format=PdfOut,
    )
    out = resp.parsed_output
    eqs = [Equation(id=f"eq:{i+1}", latex=e.latex, context=e.context)
           for i, e in enumerate(out.equations)]
    return eqs, out.title


# ---------------------------------------------------------------------------
# GitHub
# ---------------------------------------------------------------------------

def fetch_github(repo_url: str, *, subdir: str | None = None) -> list[CodeUnit]:
    """Shallow-clone the repo and AST-extract every Python code unit."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["git", "clone", "--depth", "1", "--quiet", repo_url, tmp],
            check=True, capture_output=True, text=True,
        )
        root = Path(tmp) / subdir if subdir else Path(tmp)
        units: list[CodeUnit] = []
        for py in sorted(root.rglob("*.py")):
            if any(part in {".venv", "venv", "build", "dist", "tests", "test"} for part in py.parts):
                continue
            rel = py.relative_to(tmp)
            try:
                units.extend(pipeline.extract_code_units(py.read_text("utf-8", "replace"), str(rel)))
            except SyntaxError:
                continue
        return units


def _signature(u: CodeUnit) -> str:
    lines = u.source.splitlines()
    head = lines[0].strip() if lines else u.name
    doc = ""
    for ln in lines[1:6]:
        s = ln.strip().strip('"\'')
        if s:
            doc = s
            break
    return f"{u.name}  [{u.location}, {len(lines)} lines]  {head}" + (f"  — {doc[:80]}" if doc else "")


def select_modules(
    equations: list[Equation], units: list[CodeUnit], *, paper_title: str, k: int = 6,
) -> list[CodeUnit]:
    """Retrieval-style narrowing: rank all code units against the paper's
    equations and keep the top-k. Anthropic has no embeddings API, so we use a
    cheap Haiku ranker over compact signatures rather than feeding the whole repo
    into the (expensive) alignment stage."""
    if len(units) <= k:
        return units

    from pydantic import BaseModel

    class Picked(BaseModel):
        names: list[str]

    eq_block = "\n".join(f"- [{e.id}] {e.latex}" for e in equations)
    sig_block = "\n".join(_signature(u) for u in units)
    user = prompts.SELECT_USER_TEMPLATE.format(
        paper_title=paper_title, k=k, equations_block=eq_block, signatures_block=sig_block,
    )
    resp = pipeline._client().messages.parse(
        model=pipeline.MODEL_EXTRACT,
        max_tokens=1000,
        system=prompts.SELECT_SYSTEM,
        messages=[{"role": "user", "content": user}],
        output_format=Picked,
    )
    chosen = set(resp.parsed_output.names)
    picked = [u for u in units if u.name in chosen]
    return picked or units[:k]
