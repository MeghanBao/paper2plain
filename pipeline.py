"""paper2plain — core pipeline: paper equations + repo code -> aligned,
plain-language teaching units (equation <-> code <-> intuition).

This is the MVP kernel that the web app will wrap. It has four stages:

    1. extract   (cheap, deterministic-ish) — pull equations from LaTeX and
                  code units from source. Haiku or pure regex/AST.
    2. align     (Opus, structured) — map each equation to its implementing code.
    3. explain   (Opus, structured) — turn each aligned pair into a teaching unit.
    4. assemble  — one JSON document the renderer consumes.

Run the whole thing on the bundled fixture:

    export ANTHROPIC_API_KEY=...
    python pipeline.py fixtures/attention --repo-name minGPT --paper-name "Attention Is All You Need"

Add --dry-run to skip the API and just print what would be sent.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, Field

import prompts

MODEL_REASON = "claude-opus-4-8"   # alignment + explanation (reasoning-heavy)
MODEL_EXTRACT = "claude-haiku-4-5"  # reserved for LLM-assisted extraction; unused by the regex/AST path


# ---------------------------------------------------------------------------
# Data model (also the structured-output schema for the LLM stages)
# ---------------------------------------------------------------------------

@dataclass
class Equation:
    id: str          # LaTeX \label, e.g. "eq:attention"
    latex: str
    context: str     # surrounding prose, trimmed


@dataclass
class CodeUnit:
    name: str        # qualified name, e.g. "CausalSelfAttention.forward"
    location: str    # "file.py:12-40"
    source: str


class Alignment(BaseModel):
    equation_id: str = Field(description="label of the equation this span implements")
    code_name: str = Field(description="name of the code unit containing the span")
    code_span: str = Field(description="the smallest faithful lines of code implementing the equation")
    confidence: float = Field(description="0..1; below 0.5 means plausible-but-unverified")
    evidence: str = Field(description="concrete grounds for the match (var names, comments, op order, shapes)")


class Alignments(BaseModel):
    alignments: list[Alignment]


class SymbolBinding(BaseModel):
    symbol: str = Field(description="a math symbol from the equation, e.g. 'Q' or 'd_k'")
    code_name: str = Field(description="the code variable holding it, e.g. 'q' or 'k.size(-1)'")
    meaning: str = Field(description="one line on what it is")


class TeachingUnit(BaseModel):
    plain: str
    analogy: str = Field(description="one faithful analogy, or empty string if none is safe")
    symbol_map: list[SymbolBinding]
    gotchas: list[str]


@dataclass
class Section:
    """One assembled equation<->code<->intuition block for the renderer."""
    equation: Equation
    alignment: Alignment
    teaching: TeachingUnit


# ---------------------------------------------------------------------------
# Stage 1 — extraction
# ---------------------------------------------------------------------------

_EQ_RE = re.compile(
    r"\\begin\{equation\}(?P<body>.*?)\\end\{equation\}", re.DOTALL
)
_LABEL_RE = re.compile(r"\\label\{(?P<label>[^}]+)\}")


def extract_equations(tex: str) -> list[Equation]:
    """Pull \\begin{equation} blocks with their \\label and a window of prose
    before them as context. Deliberately simple — the paper's LaTeX is
    structured, so we don't need an LLM here for the common case."""
    out: list[Equation] = []
    for m in _EQ_RE.finditer(tex):
        body = m.group("body").strip()
        label_m = _LABEL_RE.search(body)
        label = label_m.group("label") if label_m else f"eq:{len(out) + 1}"
        latex = _LABEL_RE.sub("", body).strip()
        # context = the paragraph immediately preceding the equation
        preceding = tex[: m.start()].strip().split("\n\n")
        context = re.sub(r"\s+", " ", preceding[-1]).strip() if preceding else ""
        out.append(Equation(id=label, latex=latex, context=context[-600:]))
    return out


def extract_code_units(source: str, filename: str) -> list[CodeUnit]:
    """AST-walk a Python file into functions/classes/methods with source spans."""
    tree = ast.parse(source)
    lines = source.splitlines()
    out: list[CodeUnit] = []

    def span(node) -> str:
        return "\n".join(lines[node.lineno - 1 : node.end_lineno])

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(CodeUnit(node.name, f"{filename}:{node.lineno}-{node.end_lineno}", span(node)))
        elif isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    qn = f"{node.name}.{sub.name}"
                    out.append(CodeUnit(qn, f"{filename}:{sub.lineno}-{sub.end_lineno}", span(sub)))
    return out


# ---------------------------------------------------------------------------
# Stage 2 + 3 — the LLM stages
# ---------------------------------------------------------------------------

def _client():
    import anthropic

    return anthropic.Anthropic()


def align(equations: list[Equation], code: list[CodeUnit], *, paper_name: str, repo_name: str) -> Alignments:
    eq_block = "\n\n".join(
        f"[{e.id}]\n  latex: {e.latex}\n  context: {e.context}" for e in equations
    )
    code_block = "\n\n".join(
        f"### {c.name} ({c.location})\n```python\n{c.source}\n```" for c in code
    )
    user = prompts.ALIGN_USER_TEMPLATE.format(
        paper_name=paper_name, repo_name=repo_name,
        equations_block=eq_block, code_block=code_block,
    )
    resp = _client().messages.parse(
        model=MODEL_REASON,
        max_tokens=8000,
        thinking={"type": "adaptive"},
        system=prompts.ALIGN_SYSTEM,
        messages=[{"role": "user", "content": user}],
        output_format=Alignments,
    )
    return resp.parsed_output


def explain(eq: Equation, al: Alignment) -> TeachingUnit:
    user = prompts.EXPLAIN_USER_TEMPLATE.format(
        equation_id=eq.id, equation_latex=eq.latex, equation_context=eq.context,
        code_name=al.code_name, code_location="", code_span=al.code_span, evidence=al.evidence,
    )
    resp = _client().messages.parse(
        model=MODEL_REASON,
        max_tokens=4000,
        thinking={"type": "adaptive"},
        system=prompts.EXPLAIN_SYSTEM,
        messages=[{"role": "user", "content": user}],
        output_format=TeachingUnit,
    )
    return resp.parsed_output


# ---------------------------------------------------------------------------
# Stage 4 — assemble
# ---------------------------------------------------------------------------

def build(fixture_dir: Path, *, paper_name: str, repo_name: str, dry_run: bool) -> dict:
    tex = (fixture_dir / "paper.tex").read_text()
    equations = extract_equations(tex)

    code: list[CodeUnit] = []
    for py in sorted(fixture_dir.glob("*.py")):
        if py.name == "__init__.py":
            continue
        code.extend(extract_code_units(py.read_text(), py.name))

    print(f"extracted {len(equations)} equations, {len(code)} code units")
    if dry_run:
        for e in equations:
            print(f"  eq  {e.id}: {e.latex[:60]}")
        for c in code:
            print(f"  code {c.name} ({c.location})")
        return {}

    al = align(equations, code, paper_name=paper_name, repo_name=repo_name)
    eq_by_id = {e.id: e for e in equations}
    sections = []
    for a in al.alignments:
        eq = eq_by_id.get(a.equation_id)
        if eq is None:
            continue
        tu = explain(eq, a)
        sections.append({
            "equation": {"id": eq.id, "latex": eq.latex, "context": eq.context},
            "alignment": a.model_dump(),
            "teaching": tu.model_dump(),
        })

    return {
        "paper": paper_name,
        "repo": repo_name,
        "sections": sections,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("fixture_dir", type=Path, help="dir with paper.tex + *.py")
    ap.add_argument("--paper-name", default="Unknown paper")
    ap.add_argument("--repo-name", default="reference implementation")
    ap.add_argument("--dry-run", action="store_true", help="extract only; no API calls")
    ap.add_argument("-o", "--out", type=Path, default=Path("output.json"))
    args = ap.parse_args()

    doc = build(args.fixture_dir, paper_name=args.paper_name, repo_name=args.repo_name, dry_run=args.dry_run)
    if doc:
        args.out.write_text(json.dumps(doc, indent=2, ensure_ascii=False))
        print(f"wrote {args.out} ({len(doc['sections'])} sections)")


if __name__ == "__main__":
    main()
