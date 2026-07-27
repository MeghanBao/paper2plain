"""Minimal renderer: pipeline JSON -> self-contained three-column HTML
(equation | code | plain-language). KaTeX + highlight.js from CDN. This is a
throwaway preview of the web app's core view — enough to eyeball quality.

    python render.py output.json -o course.html
    # or preview the golden fixture:
    python render.py fixtures/attention/golden_output.json -o course.html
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
<style>
 body{{font:16px/1.6 -apple-system,Segoe UI,Roboto,sans-serif;margin:0;color:#1a1a1a;background:#faf9f7}}
 header{{padding:2rem 3rem;border-bottom:1px solid #e5e2dc}}
 header h1{{margin:0;font-size:1.4rem}} header p{{margin:.3rem 0 0;color:#777}}
 .sec{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:1px;background:#e5e2dc;border-bottom:1px solid #e5e2dc}}
 .col{{background:#fff;padding:1.4rem 1.6rem;min-width:0}}
 .col h3{{margin:0 0 .8rem;font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:#999}}
 .eq{{font-size:1.05rem;padding:.6rem 0}}
 pre{{margin:0;font-size:.82rem;overflow-x:auto;border-radius:6px}}
 .conf{{font-size:.72rem;color:#999;margin-top:.6rem}}
 .analogy{{font-style:italic;color:#555;border-left:3px solid #d8c9a8;padding-left:.8rem;margin:.8rem 0}}
 .syms{{font-size:.85rem;margin:.8rem 0}} .syms code{{background:#f2efe9;padding:.05rem .3rem;border-radius:3px}}
 .gotchas li{{font-size:.88rem;margin:.4rem 0}}
 .gotchas{{background:#fff8ee;border:1px solid #f0e3cb;border-radius:6px;padding:.6rem 1rem .6rem 1.6rem}}
 @media(max-width:900px){{.sec{{grid-template-columns:1fr}}}}
</style></head><body>
<header><h1>{title}</h1><p>{repo} &nbsp;·&nbsp; equation ⇄ code ⇄ intuition</p></header>
{sections}
<script>window.addEventListener("load",function(){{
 renderMathInElement(document.body,{{delimiters:[{{left:"$$",right:"$$",display:true}},{{left:"$",right:"$",display:false}}]}});
 document.querySelectorAll("pre code").forEach(function(b){{hljs.highlightElement(b);}});
}});</script>
</body></html>"""

SECTION = """<section class="sec">
 <div class="col"><h3>Paper · {eqid}</h3>
   <div class="eq">$${latex}$$</div>
   <div class="syms">{symbols}</div></div>
 <div class="col"><h3>Code · {code_name}</h3>
   <pre><code class="language-python">{code}</code></pre>
   <div class="conf">alignment confidence: {conf:.0%}</div></div>
 <div class="col"><h3>In plain terms</h3>
   <p>{plain}</p>{analogy}
   <ul class="gotchas">{gotchas}</ul></div>
</section>"""


def render(doc: dict) -> str:
    secs = []
    for s in doc["sections"]:
        eq, al, tu = s["equation"], s["alignment"], s["teaching"]
        symbols = " ".join(
            f'<div><code>{html.escape(b["code_name"])}</code> — {html.escape(b["symbol"])}: {html.escape(b["meaning"])}</div>'
            for b in tu["symbol_map"]
        )
        analogy = f'<div class="analogy">{html.escape(tu["analogy"])}</div>' if tu.get("analogy") else ""
        gotchas = "".join(f"<li>{html.escape(g)}</li>" for g in tu["gotchas"])
        secs.append(SECTION.format(
            eqid=html.escape(eq["id"]), latex=eq["latex"],
            symbols=symbols, code_name=html.escape(al["code_name"]),
            code=html.escape(al["code_span"]), conf=al["confidence"],
            plain=html.escape(tu["plain"]), analogy=analogy, gotchas=gotchas,
        ))
    return PAGE.format(
        title=html.escape(doc["paper"]), repo=html.escape(doc["repo"]),
        sections="\n".join(secs),
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("json_path", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=Path("course.html"))
    args = ap.parse_args()
    doc = json.loads(args.json_path.read_text())
    args.out.write_text(render(doc))
    print(f"wrote {args.out} — open it in a browser")


if __name__ == "__main__":
    main()
