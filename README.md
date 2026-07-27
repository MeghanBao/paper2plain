# paper2plain

Turn a research paper **and its reference code** into a plain-language walkthrough
that lines up, side by side:

```
  Paper (equation)   ⇄   Code (implementation)   ⇄   Intuition (plain terms)
```

Unlike a generic "codebase → course" tool, the point here is the **bridge between
the math and the code**: which line implements Eq. (3), why the `1/sqrt(d_k)` is
there, where the code quietly diverges from the paper.

This repo is the **pipeline kernel** — the reasoning core that a web app will wrap.

## Pipeline

```
paper.tex ─┐
           ├─ 1. extract ──► equations + code units
repo/*.py ─┘                       │
                                   ▼
                        2. align  (Opus, structured)   equation ↔ code span + evidence + confidence
                                   │
                                   ▼
                        3. explain (Opus, structured)  plain + analogy + symbol map + gotchas
                                   │
                                   ▼
                        4. assemble ──► output.json ──► render.py ──► course.html
```

- **extract** — `\begin{equation}` blocks (with `\label` + context) via regex;
  Python functions/classes via `ast`. No LLM needed for structured LaTeX.
- **align / explain** — `claude-opus-4-8` with adaptive thinking and structured
  outputs (`messages.parse`), so each stage returns typed JSON.
- Prompts live in `prompts.py`, not hardcoded in call sites.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# extraction only, no API key, no cost:
python pipeline.py fixtures/attention --dry-run

# full run:
export ANTHROPIC_API_KEY=...
python pipeline.py fixtures/attention \
  --paper-name "Attention Is All You Need" --repo-name minGPT
python render.py output.json -o course.html   # open in a browser
```

## The quality bar

`fixtures/attention/golden_output.json` is a **hand-authored** target output for
the scaled dot-product + multi-head attention equations against a minGPT-style
`CausalSelfAttention`. It's the bar the `align` + `explain` prompts are tuned to
hit. Preview it without spending anything:

```bash
python render.py fixtures/attention/golden_output.json -o course.html
```

Note what makes it good: the alignment cites *concrete evidence* and a confidence
score, the symbol map ties every math symbol to a real variable, and the gotchas
call out the causal mask (in the code, **not** in the equation) and the fused
QKV projection — the exact spots where code and paper diverge.

## Status / roadmap

- [x] MVP kernel: extract → align → explain → render, verified on the attention fixture
- [ ] arXiv ingestion (pull LaTeX source tarball; PDF fallback)
- [ ] GitHub repo ingestion + retrieval-based module selection (don't feed whole repos)
- [ ] Web app: paste an arXiv link + repo URL → async job → interactive page
- [ ] Interactivity: click an equation to highlight its code; data-flow diagrams; quizzes
```
