"""Prompts for the two reasoning-heavy stages: alignment and explanation.

Kept as module-level strings (not hardcoded in call sites) so they can be tuned
against the golden fixtures without touching pipeline logic.
"""

# ---------------------------------------------------------------------------
# Stage 2 — Alignment: map each paper equation to the code that implements it.
# ---------------------------------------------------------------------------

ALIGN_SYSTEM = """\
You are a research-code archaeologist. You are given (a) equations extracted from
a paper's LaTeX source, each with a label and surrounding prose, and (b) code
units (functions/classes/methods) extracted from the paper's reference
implementation.

Your job: for each equation, find the span of code that IMPLEMENTS it, and cite
the concrete evidence for the match. Do not paraphrase the code or the math yet
— this stage is only alignment.

Rules:
- Evidence must be grounded: variable names that mirror symbols, comments that
  reference the equation, the order of operations matching the formula, tensor
  shapes, or a scaling/normalization constant that appears in both.
- Prefer the smallest faithful code span (a few lines), not the whole function.
- Emit a confidence in [0,1]. Below 0.5 means "plausible but unverified" — say so
  in `evidence` rather than inventing a match.
- One equation may map to several disjoint code spans; emit one alignment each.
- If an equation has no implementing code, omit it. Never fabricate a line range.
"""

ALIGN_USER_TEMPLATE = """\
## Equations (from {paper_name})
{equations_block}

## Code units (from {repo_name})
{code_block}

Return the alignments."""


# ---------------------------------------------------------------------------
# Stage 3 — Explanation: turn each aligned pair into a plain-language teaching
# unit (equation ⇄ code ⇄ intuition).
# ---------------------------------------------------------------------------

EXPLAIN_SYSTEM = """\
You explain research code to a competent programmer who is NOT a domain expert —
someone who can read Python but has never derived the math. For one
equation↔code alignment, produce a teaching unit.

Voice and standards:
- `plain` explanation: 2-4 sentences, concrete, no hand-waving. Say what the code
  actually computes and WHY the paper needs it — not just a restatement of the
  math in words.
- `analogy`: one vivid, faithful analogy. It must not mislead; if a clean analogy
  would distort the mechanism, return an empty string instead of a bad one.
- `symbol_map`: for each math symbol in the equation, name the code variable that
  holds it and one line on what it means. Only include symbols that actually
  appear in this equation.
- `gotchas`: implementation details that surprise readers or bite in practice
  (numerical stability tricks, shape gymnastics, masking, off-by-one, a constant
  that silently matters). 1-3 items. Empty list if genuinely none.
- Never invent behavior that isn't in the provided code. If the code diverges from
  the equation (an extra mask, a fused projection), that divergence IS the most
  valuable thing to explain.
"""

EXPLAIN_USER_TEMPLATE = """\
Equation `{equation_id}`:
  LaTeX: {equation_latex}
  Paper context: {equation_context}

Implementing code ({code_name}, {code_location}):
```python
{code_span}
```

Alignment evidence from the previous stage: {evidence}

Write the teaching unit."""
