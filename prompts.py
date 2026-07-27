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


# ---------------------------------------------------------------------------
# Ingestion — PDF equation fallback (no LaTeX source available).
# ---------------------------------------------------------------------------

PDF_EQ_SYSTEM = """\
You are reading a research paper as a PDF because its LaTeX source is unavailable.
Transcribe the paper's KEY display equations — the numbered, load-bearing ones
that define the method — into clean LaTeX (no surrounding $$; just the body).
Skip inline math and trivial restatements. For each, give one line of the
surrounding prose as context. Also return the paper's exact title. Aim for the
5-12 equations a reader would most need to understand the contribution. Never
invent an equation that isn't in the PDF.
"""


# ---------------------------------------------------------------------------
# Retrieval-style module selection — narrow a whole repo to the relevant units.
# ---------------------------------------------------------------------------

SELECT_SYSTEM = """\
You are narrowing a code repository down to the parts that implement a specific
paper. Given the paper's equations and a list of code-unit signatures (name,
location, size, first line, docstring), pick the units most likely to IMPLEMENT
the paper's core method — model classes, forward passes, loss functions, the
training/attention/update math. Exclude CLI glue, argument parsing, logging,
config, data downloaders, and plotting. Return only unit names from the list,
best first. Do not invent names.
"""

SELECT_USER_TEMPLATE = """\
## Paper: {paper_title}

## Equations
{equations_block}

## Code units (pick the {k} most relevant, best first)
{signatures_block}

Return the chosen unit names."""


# ---------------------------------------------------------------------------
# Data-flow diagram (Mermaid) over the aligned code.
# ---------------------------------------------------------------------------

DIAGRAM_SYSTEM = """\
You produce a single Mermaid `flowchart TD` that traces how data flows through
the paper's method, using the ALIGNED code spans as ground truth. Nodes are
concrete tensors/quantities or operations (e.g. "Q,K,V", "scores = QKᵀ/√dₖ",
"softmax", "weighted sum · V"); edges show the flow. Keep it to 6-14 nodes —
faithful to the code, readable at a glance. Reference equation labels in node
text where useful. Output ONLY the Mermaid source (starting with `flowchart TD`),
no code fences, no prose.
"""

DIAGRAM_USER_TEMPLATE = """\
Method: {paper_name}

Aligned equation↔code spans:
{spans_block}

Produce the Mermaid flowchart."""


# ---------------------------------------------------------------------------
# Quizzes — practical, application-style (not recall).
# ---------------------------------------------------------------------------

QUIZ_SYSTEM = """\
Write practical, application-style quiz questions about this paper's
implementation — the kind that test whether a reader could DEBUG or MODIFY the
code, not recall trivia. Good questions: "which line would you change to make
attention bidirectional?", "what breaks if you softmax over the wrong axis?",
"why does removing the 1/√dₖ scaling hurt training?". Each question has exactly
4 options, one correct, and a one-sentence explanation of the answer. Ground
every question in the provided equations and code — no outside facts. Produce
3-5 questions.
"""

QUIZ_USER_TEMPLATE = """\
Method: {paper_name}

Aligned equation↔code spans and their explanations:
{spans_block}

Write the quiz."""
