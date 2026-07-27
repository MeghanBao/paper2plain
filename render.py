"""Renderer: pipeline JSON -> self-contained interactive HTML.

Three-column teaching units (equation | code | plain), plus:
  - click an equation to highlight the code that implements it
  - a Mermaid data-flow diagram (if `diagram` present)
  - interactive quizzes (if `quiz` present)

KaTeX / highlight.js / Mermaid from CDN. Degrades gracefully when diagram/quiz
are absent (e.g. the golden fixture).

    python render.py output.json -o course.html
"""

import argparse
import html
import json
from pathlib import Path

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.css">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/highlightjs/cdn-release@11.9.0/build/styles/github.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/contrib/auto-render.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/gh/highlightjs/cdn-release@11.9.0/build/highlight.min.js"></script>
<script type="module">
 import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs";
 mermaid.initialize({{startOnLoad:true,theme:"neutral"}});
</script>
<style>
 :root{{--line:#e5e2dc;--accent:#c9772f;--warm:#faf9f7}}
 body{{font:16px/1.6 -apple-system,Segoe UI,Roboto,sans-serif;margin:0;color:#1a1a1a;background:var(--warm)}}
 header{{padding:2rem 3rem 1.4rem;border-bottom:1px solid var(--line)}}
 header h1{{margin:0;font-size:1.4rem}} header p{{margin:.3rem 0 0;color:#777}}
 .panel{{padding:1.4rem 3rem;border-bottom:1px solid var(--line);background:#fff}}
 .panel h2{{margin:0 0 .8rem;font-size:.75rem;letter-spacing:.08em;text-transform:uppercase;color:#999}}
 .mermaid{{background:var(--warm);border-radius:8px;padding:1rem;overflow-x:auto}}
 .sec{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:1px;background:var(--line);border-bottom:1px solid var(--line)}}
 .col{{background:#fff;padding:1.4rem 1.6rem;min-width:0}}
 .col h3{{margin:0 0 .8rem;font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:#999}}
 .eq{{font-size:1.05rem;padding:.6rem;cursor:pointer;border-radius:6px;transition:background .15s}}
 .eq:hover{{background:#f6f2ea}} .eq::after{{content:" ⟶ code";font-size:.65rem;color:#bbb;letter-spacing:.05em}}
 pre{{margin:0;font-size:.82rem;overflow-x:auto;border-radius:6px;transition:box-shadow .2s,background .2s}}
 .codewrap.flash pre{{box-shadow:0 0 0 3px var(--accent);background:#fff8f0}}
 .conf{{font-size:.72rem;color:#999;margin-top:.6rem}}
 .analogy{{font-style:italic;color:#555;border-left:3px solid #d8c9a8;padding-left:.8rem;margin:.8rem 0}}
 .syms{{font-size:.85rem;margin:.8rem 0}} .syms code{{background:#f2efe9;padding:.05rem .3rem;border-radius:3px}}
 .gotchas{{background:#fff8ee;border:1px solid #f0e3cb;border-radius:6px;padding:.6rem 1rem .6rem 1.6rem}}
 .gotchas li{{font-size:.88rem;margin:.4rem 0}}
 .quiz{{max-width:820px}} .q{{margin:0 0 1.4rem;padding-bottom:1rem;border-bottom:1px dashed var(--line)}}
 .q p{{font-weight:600;margin:0 0 .6rem}}
 .opt{{display:block;width:100%;text-align:left;margin:.3rem 0;padding:.5rem .8rem;border:1px solid var(--line);
   border-radius:6px;background:#fff;cursor:pointer;font:inherit}}
 .opt:hover{{background:#f6f2ea}} .opt.right{{background:#e7f5ea;border-color:#8ac79b}}
 .opt.wrong{{background:#fbe9e9;border-color:#e0a0a0}}
 .explain{{font-size:.85rem;color:#555;margin:.5rem 0 0;display:none}} .q.answered .explain{{display:block}}
 @media(max-width:900px){{.sec{{grid-template-columns:1fr}}}}
</style></head><body>
<header><h1>{title}</h1><p>{repo} &nbsp;·&nbsp; equation ⇄ code ⇄ intuition</p></header>
{diagram}
{sections}
{quiz}
<script>window.addEventListener("load",function(){{
 renderMathInElement(document.body,{{delimiters:[{{left:"$$",right:"$$",display:true}},{{left:"$",right:"$",display:false}}]}});
 document.querySelectorAll("pre code").forEach(function(b){{hljs.highlightElement(b);}});
 // click equation -> flash its paired code column
 document.querySelectorAll(".eq").forEach(function(eq){{
   eq.addEventListener("click",function(){{
     var w=document.querySelector('.codewrap[data-sec="'+eq.dataset.sec+'"]');
     if(!w)return; w.classList.remove("flash"); void w.offsetWidth; w.classList.add("flash");
     w.scrollIntoView({{behavior:"smooth",block:"center"}});
   }});
 }});
 // quiz
 document.querySelectorAll(".q").forEach(function(q){{
   var ans=+q.dataset.answer;
   q.querySelectorAll(".opt").forEach(function(o,i){{
     o.addEventListener("click",function(){{
       if(q.classList.contains("answered"))return;
       q.classList.add("answered");
       q.querySelectorAll(".opt")[ans].classList.add("right");
       if(i!==ans)o.classList.add("wrong");
     }});
   }});
 }});
}});</script>
</body></html>"""

SECTION = """<section class="sec">
 <div class="col"><h3>Paper · {eqid}</h3>
   <div class="eq" data-sec="{i}">$${latex}$$</div>
   <div class="syms">{symbols}</div></div>
 <div class="col codewrap" data-sec="{i}"><h3>Code · {code_name}</h3>
   <pre><code class="language-python">{code}</code></pre>
   <div class="conf">alignment confidence: {conf:.0%}</div></div>
 <div class="col"><h3>In plain terms</h3>
   <p>{plain}</p>{analogy}
   <ul class="gotchas">{gotchas}</ul></div>
</section>"""

QUESTION = """<div class="q" data-answer="{answer}">
 <p>{question}</p>{options}
 <p class="explain">{explanation}</p></div>"""


def render(doc: dict) -> str:
    secs = []
    for i, s in enumerate(doc["sections"]):
        eq, al, tu = s["equation"], s["alignment"], s["teaching"]
        symbols = " ".join(
            f'<div><code>{html.escape(b["code_name"])}</code> — {html.escape(b["symbol"])}: {html.escape(b["meaning"])}</div>'
            for b in tu["symbol_map"]
        )
        analogy = f'<div class="analogy">{html.escape(tu["analogy"])}</div>' if tu.get("analogy") else ""
        gotchas = "".join(f"<li>{html.escape(g)}</li>" for g in tu["gotchas"])
        secs.append(SECTION.format(
            i=i, eqid=html.escape(eq["id"]), latex=eq["latex"], symbols=symbols,
            code_name=html.escape(al["code_name"]), code=html.escape(al["code_span"]),
            conf=al["confidence"], plain=html.escape(tu["plain"]), analogy=analogy, gotchas=gotchas,
        ))

    diagram_html = ""
    if doc.get("diagram"):
        diagram_html = (
            '<div class="panel"><h2>Data flow</h2>'
            f'<div class="mermaid">{html.escape(doc["diagram"])}</div></div>'
        )

    quiz_html = ""
    if doc.get("quiz"):
        qs = []
        for q in doc["quiz"]:
            opts = "".join(f'<button class="opt">{html.escape(o)}</button>' for o in q["options"])
            qs.append(QUESTION.format(
                answer=q["answer_index"], question=html.escape(q["question"]),
                options=opts, explanation=html.escape(q["explanation"]),
            ))
        quiz_html = f'<div class="panel quiz"><h2>Check yourself</h2>{"".join(qs)}</div>'

    return PAGE.format(
        title=html.escape(doc["paper"]), repo=html.escape(doc["repo"]),
        diagram=diagram_html, sections="\n".join(secs), quiz=quiz_html,
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("json_path", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=Path("course.html"))
    args = ap.parse_args()
    args.out.write_text(render(json.loads(args.json_path.read_text())))
    print(f"wrote {args.out} — open it in a browser")


if __name__ == "__main__":
    main()
