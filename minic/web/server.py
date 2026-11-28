"""A small local web server for the Mini compiler UI.

    python -m minic serve            # then open http://localhost:8000

Only the Python standard library is used. The API is JSON over HTTP:

    GET  /api/examples      the example programs
    GET  /api/providers     which AI providers have a key set
    POST /api/compile       compile (and run) a program; every phase comes back
    POST /api/ask           English -> Mini, streamed as one JSON object per line
    POST /api/upload        save an uploaded image under out/uploads/
    GET  /files/<path>      images and files from examples/ and out/
"""
import base64
import glob
import json
import mimetypes
import os
import re
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from .. import ai
from ..codegen import generate
from ..errors import CompileError, CompileErrors
from ..explain import explain
from ..lexer import tokenize
from ..lower import lower
from ..parser import parse
from ..printer import ast_tree
from ..runtime import MiniRuntimeError, Runtime
from ..semantic import check

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
SERVED_DIRS = ("examples", "out")
LOCK = threading.Lock()          # one program runs at a time (it may chdir / write files)


# ---------- compiling ----------

def error_dict(e, source):
    return {"phase": e.phase, "message": e.message, "line": e.line, "col": e.col,
            "length": e.length, "hint": e.hint, "text": e.format(source, "program.mini")}


def compile_and_run(source, optimize=True, run=True):
    """Run every phase, timing each one, and collect what the UI shows."""
    res = {"ok": False, "errors": [], "timings": {}, "output": [], "files": [],
           "loaded": [], "notes": [], "runtime_error": None}
    t = time.perf_counter

    def timed(name, fn):
        start = t()
        value = fn()
        res["timings"][name] = round((t() - start) * 1000, 2)
        return value

    try:
        tokens = timed("lexer", lambda: tokenize(source))
        res["tokens"] = [{"line": k.line, "col": k.col, "kind": k.kind, "text": k.text}
                         for k in tokens if k.kind != "EOF"]
        ast = timed("parser", lambda: parse(tokens))
        checker = timed("semantic", lambda: check(ast))
    except (CompileError, CompileErrors) as e:
        errs = e.errors if isinstance(e, CompileErrors) else [e]
        res["errors"] = [error_dict(x, source) for x in errs]
        return res

    res["ast"] = ast_tree(ast)
    res["english"] = explain(ast)
    res["symbols"] = (
        [{"function": "(global)", "name": f.name, "type": f"fn({', '.join(f.params)}) -> {f.ret}",
          "kind": "function", "depth": "–", "line": f.line} for f in checker.functions.values()]
        + [{"function": s.function, "name": s.name, "type": s.type, "kind": s.kind,
            "depth": s.depth, "line": s.line} for s in checker.symbols])

    fresh = parse(tokens)
    check(fresh)
    lowered, folds = timed("lowering", lambda: lower(fresh, fold=optimize))
    wat = timed("codegen", lambda: generate(lowered, source))
    res.update(wat=wat, folds=folds, ok=True)
    try:
        from wasmtime import wat2wasm
        res["wasm_bytes"] = len(wat2wasm(wat))
    except Exception:
        res["wasm_bytes"] = None

    if run:
        out = []
        rt = Runtime(out=out.append)
        start = t()
        try:
            rt.run(wat)
        except MiniRuntimeError as e:
            res["runtime_error"] = str(e)
        res["timings"]["run"] = round((t() - start) * 1000, 2)
        res["output"] = out
        res["files"] = [file_info(p) for p in rt.saved]
        res["loaded"] = [file_info(p) for p in rt.loaded]
        res["notes"] = rt.notes
    return res


def file_info(path):
    if re.match(r"https?://", path):
        return {"path": path, "url": path}
    rel = os.path.relpath(os.path.abspath(path), ROOT).replace(os.sep, "/")
    stamp = int(time.time() * 1000)
    return {"path": path, "url": f"/files/{rel}?v={stamp}"}


def examples():
    items = []
    for path in sorted(glob.glob(os.path.join(ROOT, "examples", "*.mini"))) + \
            sorted(glob.glob(os.path.join(ROOT, "examples", "errors", "*.mini"))):
        with open(path, encoding="utf-8") as f:
            source = f.read()
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        first = source.splitlines()[0] if source else ""
        items.append({"file": rel, "source": source,
                      "summary": first[2:].strip() if first.startswith("//") else ""})
    return items


def providers():
    have = {"gemini": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
            "openai": "OPENAI_API_KEY"}
    found = [p for p, key in have.items() if os.environ.get(key)]
    return {"available": found + ["demo"], "default": ai.pick_provider()}


# ---------- HTTP ----------

class Handler(BaseHTTPRequestHandler):
    server_version = "MiniCompiler/1.0"

    def log_message(self, fmt, *args):
        pass

    def send_json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        if not os.path.isfile(path):
            return self.send_error(404)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith(".mini"):
            ctype = "text/plain; charset=utf-8"
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/api/examples":
            return self.send_json(examples())
        if path == "/api/providers":
            return self.send_json(providers())
        if path.startswith("/files/"):
            rel = os.path.normpath(path[len("/files/"):])
            if rel.split(os.sep)[0] not in SERVED_DIRS or rel.startswith(".."):
                return self.send_error(403)
            return self.send_file(os.path.join(ROOT, rel))
        if path == "/":
            path = "/index.html"
        target = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not target.startswith(STATIC):
            return self.send_error(403)
        return self.send_file(target)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.body()
        except json.JSONDecodeError:
            return self.send_json({"error": "bad JSON"}, 400)

        if path == "/api/compile":
            with LOCK:
                res = compile_and_run(data.get("source", ""), data.get("optimize", True),
                                      data.get("run", True))
            return self.send_json(res)

        if path == "/api/upload":
            name = re.sub(r"[^A-Za-z0-9_.-]", "_", data.get("name", "upload.png"))[-60:]
            raw = base64.b64decode(data.get("data", "").split(",")[-1])
            os.makedirs(os.path.join(ROOT, "out", "uploads"), exist_ok=True)
            rel = f"out/uploads/{int(time.time())}_{name}"
            with open(os.path.join(ROOT, rel), "wb") as f:
                f.write(raw)
            return self.send_json({"path": rel, "url": "/" + "files/" + rel})

        if path == "/api/ask":
            return self.stream_ask(data)
        return self.send_error(404)

    def stream_ask(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        def emit(event):
            try:
                self.wfile.write((json.dumps(event) + "\n").encode())
                self.wfile.flush()
            except BrokenPipeError:
                pass

        with LOCK:
            result = ai.ask(data.get("request", ""), provider=data.get("provider") or None,
                            attempts=int(data.get("attempts", 3)), say=lambda s: None,
                            events=emit)
            if result is not None:
                emit({"type": "result", **compile_and_run(result.source)})


def serve(port=8000, open_browser=True):
    os.chdir(ROOT)                      # examples use paths relative to the repo
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://localhost:{port}"
    print(f"Mini compiler UI running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
