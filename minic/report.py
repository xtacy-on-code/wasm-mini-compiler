"""`minic report FILE`: one HTML page showing every phase of a compilation,
the program's output and the images it read and wrote.
"""
import html
import os
import time

from .compiler import compile_source
from .errors import CompileError, CompileErrors
from .explain import explain
from .printer import ast_tree, symbols_table, tokens_table
from .runtime import MiniRuntimeError, Runtime

CSS = """
*{box-sizing:border-box}body{margin:0;font:16px/1.55 system-ui,-apple-system,Segoe UI,sans-serif;
background:#f3eee4;color:#1e2a30}header{background:#1f3b40;color:#f3eee4;padding:28px 40px}
header h1{margin:0;font:600 30px Georgia,serif}header p{margin:6px 0 0;color:#c9d6d3}
nav{position:sticky;top:0;background:#e9e1d3;padding:10px 40px;display:flex;gap:18px;
flex-wrap:wrap;border-bottom:1px solid #d8cdba;z-index:2}nav a{color:#a04722;text-decoration:none;
font-weight:600}main{max-width:1150px;margin:0 auto;padding:10px 40px 60px}
section{margin-top:34px}h2{font:500 26px Georgia,serif;margin:0 0 10px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.stat{background:#fff8ee;border:1px solid #e2d8c6;border-radius:12px;padding:12px 16px}
.stat b{display:block;font-size:24px;color:#a04722}pre{background:#fffaf2;border:1px solid #e2d8c6;
border-radius:12px;padding:16px;overflow:auto;font:13.5px/1.5 ui-monospace,Menlo,Consolas,monospace;
max-height:520px}.note{color:#5e574d}.imgs{display:grid;grid-template-columns:repeat(auto-fill,
minmax(240px,1fr));gap:14px}figure{margin:0;background:#fff8ee;border:1px solid #e2d8c6;
border-radius:12px;padding:10px}figure img{width:100%;border-radius:8px}figcaption{font-size:13px;
color:#5e574d;word-break:break-all}.err{color:#a04722}.wrap{white-space:pre-wrap}
"""


def esc(s):
    return html.escape(s)


def count_nodes(text):
    return text.count("\n") + 1


def write_report(filename, source, output=None):
    name = os.path.splitext(os.path.basename(filename))[0]
    output = output or os.path.join("out", f"report_{name}.html")
    os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
    out_dir = os.path.dirname(os.path.abspath(output))

    def rel(path):
        if path.startswith("http"):
            return path
        return os.path.relpath(os.path.abspath(path), out_dir)

    sections, nav = [], []

    def add(sid, title, body):
        nav.append(f'<a href="#{sid}">{esc(title)}</a>')
        sections.append(f'<section id="{sid}"><h2>{esc(title)}</h2>{body}</section>')

    numbered = "\n".join(f"{i:>3}  {line}" for i, line in enumerate(source.splitlines(), 1))
    add("source", "Source", f"<pre>{esc(numbered)}</pre>")

    t0 = time.perf_counter()
    try:
        c = compile_source(source)
    except (CompileError, CompileErrors) as e:
        add("errors", "Compile errors", f'<pre class="err">{esc(e.format(source, filename))}</pre>')
        return finish(output, name, nav, sections, None)
    compile_ms = (time.perf_counter() - t0) * 1000

    lines = []
    rt = Runtime(out=lines.append)
    t1 = time.perf_counter()
    error = None
    try:
        rt.run(c.wat)
    except MiniRuntimeError as e:
        error = str(e)
    run_ms = (time.perf_counter() - t1) * 1000

    ast_text = ast_tree(c.ast)
    stats = [("tokens", len(c.tokens) - 1), ("AST nodes", count_nodes(ast_text)),
             ("functions", len(c.checker.functions)), ("symbols", len(c.checker.symbols)),
             ("WAT lines", c.wat.count("\n")), ("constants folded", c.folds),
             ("compile time", f"{compile_ms:.0f} ms"), ("run time", f"{run_ms:.0f} ms")]
    stat_html = "".join(f'<div class="stat"><b>{v}</b>{k}</div>' for k, v in stats)
    sections.insert(0, f'<section id="summary"><h2>Summary</h2><div class="stats">'
                       f'{stat_html}</div></section>')
    nav.insert(0, '<a href="#summary">Summary</a>')

    out_text = "\n".join(lines) + (f"\n{error}" if error else "")
    add("output", "Program output", f"<pre>{esc(out_text or '(no output)')}</pre>")
    if rt.loaded or rt.saved:
        figs = "".join(f'<figure><img src="{esc(rel(p))}"><figcaption>input: {esc(p)}'
                       f'</figcaption></figure>' for p in dict.fromkeys(rt.loaded))
        figs += "".join(f'<figure><img src="{esc(rel(p))}"><figcaption>output: {esc(p)}'
                        f'</figcaption></figure>' for p in rt.saved
                        if p.lower().endswith((".png", ".jpg", ".jpeg")))
        add("images", "Images", f'<div class="imgs">{figs}</div>')
    add("english", "In plain English", f'<pre class="wrap">{esc(explain(c.ast))}</pre>')
    add("tokens", "1. Tokens", f"<pre>{esc(tokens_table(c.tokens))}</pre>")
    add("ast", "2. Syntax tree", f"<pre>{esc(ast_text)}</pre>")
    add("symbols", "3. Symbol table", f"<pre>{esc(symbols_table(c.checker))}</pre>")
    add("wat", "4. WebAssembly (WAT)", f"<pre>{esc(c.wat)}</pre>")
    return finish(output, name, nav, sections, c)


def finish(output, name, nav, sections, c):
    page = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{esc(name)} — Mini report"
            f"</title><style>{CSS}</style></head><body><header><h1>{esc(name)}.mini</h1>"
            f"<p>Mini → WebAssembly compiler: every phase of this program</p></header>"
            f"<nav>{''.join(nav)}</nav><main>{''.join(sections)}</main></body></html>")
    with open(output, "w", encoding="utf-8") as f:
        f.write(page)
    return output
