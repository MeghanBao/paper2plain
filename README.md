# paper2plain

Turn a research paper **and its reference code** into a plain-language walkthrough
that lines up, side by side:

```
  Paper (equation)   ⇄   Code (implementation)   ⇄   Intuition (plain terms)
```

Unlike a generic "codebase → course" tool, the point here is the **bridge between
the math and the code**: which line implements Eq. (3), why the `1/sqrt(d_k)` is
there, where the code quietly diverges from the paper.

## Pipeline

```
arXiv id ─► ingest (LaTeX tarball; PDF fallback) ─► equations ─┐
                                                               ├─ align ─► explain ─► diagram + quiz ─► doc.json ─► render ─► interactive HTML
GitHub URL ─► clone ─► AST units ─► select top-k relevant ─────┘
```

| Stage | What | Model |
|---|---|---|
| **ingest** | arXiv e-print tarball → `.tex`; if no source, PDF → Claude transcribes equations | Opus (PDF only) |
| **select** | rank repo code units against the equations, keep top-k (don't feed the whole repo) | Haiku |
| **align** | map each equation to its implementing code span + evidence + confidence | Opus |
| **explain** | plain-language unit: explanation, analogy, symbol map, gotchas | Opus |
| **diagram** | Mermaid data-flow across the aligned spans | Opus |
| **quiz** | practical debug/modify questions (not recall) | Opus |

All LLM stages use `claude-opus-4-8` (adaptive thinking) with structured outputs
(`messages.parse`). Prompts live in `prompts.py`, not hardcoded.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...
```

**Web app** (paste an arXiv link + repo URL → interactive page):

```bash
uvicorn server:app --reload      # open http://127.0.0.1:8000
```

**CLI, from sources:**

```bash
python pipeline.py --arxiv 1706.03762 --repo https://github.com/karpathy/minGPT --subdir mingpt
python render.py output.json -o course.html
```

**CLI, local fixture** (extraction needs no API key/cost):

```bash
python pipeline.py fixtures/attention --dry-run
python pipeline.py fixtures/attention --paper-name "Attention Is All You Need" --repo-name minGPT
```

Preview the interactive renderer offline (diagram + click-to-highlight + quiz)
straight from the golden fixture:

```bash
python render.py fixtures/attention/golden_output.json -o course.html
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
- [x] arXiv ingestion (LaTeX source tarball; PDF fallback via Claude)
- [x] GitHub repo ingestion + retrieval-based module selection (top-k, not whole repos)
- [x] Web app: paste an arXiv link + repo URL → async job → interactive page
- [x] Interactivity: click an equation to highlight its code; Mermaid data-flow; quizzes
- [ ] Persist jobs (Redis/DB) + multi-worker; caching per arXiv id
- [ ] Real end-to-end run against a live paper+repo, tuned against the golden bar
```
