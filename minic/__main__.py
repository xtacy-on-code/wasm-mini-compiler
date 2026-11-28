"""Command-line interface.

    python -m minic run FILE [--tokens] [--ast] [--symbols] [--wat] [--no-opt]
    python -m minic build FILE [-o OUT.wat] [--wasm OUT.wasm]
    python -m minic explain FILE
    python -m minic serve [--port 8000]
    python -m minic report FILE [-o out/report.html]
"""
import argparse
import os
import sys
import time

from .compiler import compile_source
from .errors import CompileError, CompileErrors
from .runtime import MiniRuntimeError, Runtime

BOLD, DIM, RED, GREEN, CYAN, RESET = "\033[1m", "\033[2m", "\033[31m", "\033[32m", "\033[36m", "\033[0m"
if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
    BOLD = DIM = RED = GREEN = CYAN = RESET = ""


def heading(text):
    print(f"\n{BOLD}{CYAN}── {text} {'─' * max(0, 60 - len(text))}{RESET}")


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        sys.exit(f"cannot read {path}: {e}")


def compile_or_exit(source, filename, optimize=True):
    try:
        return compile_source(source, optimize=optimize)
    except (CompileError, CompileErrors) as e:
        print(RED + e.format(source, filename) + RESET, file=sys.stderr)
        sys.exit(1)


def show_phases(c, args):
    from .printer import ast_tree, symbols_table, tokens_table
    if args.tokens:
        heading(f"1. Tokens ({len(c.tokens) - 1})")
        print(tokens_table(c.tokens))
    if args.ast:
        heading("2. Syntax tree (typed)")
        print(ast_tree(c.ast))
    if args.symbols:
        heading("3. Symbol table")
        print(symbols_table(c.checker))
    if args.wat:
        heading(f"4. WebAssembly (WAT){'  ' + str(c.folds) + ' constant(s) folded' if c.folds else ''}")
        print(c.wat)


def run_wat(wat):
    heading("Program output")
    start = time.perf_counter()
    try:
        rt = Runtime().run(wat)
    except MiniRuntimeError as e:
        print(f"{RED}{e}{RESET}", file=sys.stderr)
        sys.exit(2)
    ms = (time.perf_counter() - start) * 1000
    for note in rt.notes:
        print(f"{DIM}note: {note}{RESET}")
    for path in rt.saved:
        print(f"{GREEN}saved {path}{RESET}")
    print(f"{DIM}finished in {ms:.0f} ms{RESET}")
    return rt


def cmd_run(args):
    source = read(args.file)
    c = compile_or_exit(source, args.file, optimize=not args.no_opt)
    show_phases(c, args)
    run_wat(c.wat)


def cmd_build(args):
    source = read(args.file)
    c = compile_or_exit(source, args.file)
    out = args.output or os.path.splitext(args.file)[0] + ".wat"
    with open(out, "w", encoding="utf-8") as f:
        f.write(c.wat)
    print(f"{GREEN}wrote {out}{RESET}")
    if args.wasm:
        from wasmtime import wat2wasm
        with open(args.wasm, "wb") as f:
            f.write(wat2wasm(c.wat))
        print(f"{GREEN}wrote {args.wasm}{RESET}")


def cmd_explain(args):
    from .explain import explain
    source = read(args.file)
    c = compile_or_exit(source, args.file)
    print(explain(c.ast))


def cmd_report(args):
    from .report import write_report
    source = read(args.file)
    path = write_report(args.file, source, args.output)
    print(f"{GREEN}report written to {path}{RESET}")


def cmd_serve(args):
    from .web.server import serve
    serve(args.port, open_browser=not args.no_browser)


def main(argv=None):
    p = argparse.ArgumentParser(prog="minic", description="The Mini to WebAssembly compiler")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="compile and run a program")
    r.add_argument("file")
    r.add_argument("--tokens", action="store_true", help="show the tokens")
    r.add_argument("--ast", action="store_true", help="show the syntax tree")
    r.add_argument("--symbols", action="store_true", help="show the symbol table")
    r.add_argument("--wat", action="store_true", help="show the generated WebAssembly")
    r.add_argument("--all", action="store_true", help="show every phase")
    r.add_argument("--no-opt", action="store_true", help="turn off constant folding")
    r.set_defaults(func=cmd_run)

    b = sub.add_parser("build", help="compile to a .wat (and optionally .wasm) file")
    b.add_argument("file")
    b.add_argument("-o", "--output")
    b.add_argument("--wasm", metavar="OUT.wasm")
    b.set_defaults(func=cmd_build)

    e = sub.add_parser("explain", help="describe a program in plain English")
    e.add_argument("file")
    e.set_defaults(func=cmd_explain)

    rp = sub.add_parser("report", help="write an HTML page showing every phase")
    rp.add_argument("file")
    rp.add_argument("-o", "--output", default=None)
    rp.set_defaults(func=cmd_report)

    sv = sub.add_parser("serve", help="open the web UI (playground, image studio, scraper)")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    sv.set_defaults(func=cmd_serve)

    args = p.parse_args(argv)
    if getattr(args, "all", False):
        args.tokens = args.ast = args.symbols = args.wat = True
    args.func(args)


if __name__ == "__main__":
    main()
