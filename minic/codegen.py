"""Phase 5: code generation (typed AST -> WebAssembly text, WAT).

WebAssembly is a stack machine, so every expression is compiled
children-first, then the operator (a post-order walk):

    x * 10   ->   local.get $x   i32.const 10   i32.mul

Every value is an i32 at run time:
  int, bool  -> the number itself (bool is 0 or 1)
  image      -> address of the image in linear memory
  str, list  -> a handle (an index into the host's object table)

String literals are stored in a data segment; `heap_base` tells the host
where free memory starts, like `__heap_base` in real WebAssembly toolchains.
"""
from . import astnodes as A
from .builtins import IMPORT_ARITY
from .prelude import collect

ARITH = {"+": "i32.add", "-": "i32.sub", "*": "i32.mul", "/": "i32.div_s",
         "%": "i32.rem_s", "<": "i32.lt_s", ">": "i32.gt_s", "<=": "i32.le_s",
         ">=": "i32.ge_s", "==": "i32.eq", "!=": "i32.ne", "&&": "i32.and",
         "||": "i32.or"}

DATA_START = 16


class CodeGen:
    def __init__(self, source=None):
        self.lines = source.splitlines() if source else []
        self.imports = set()
        self.prelude = set()
        self.strings = {}          # literal -> (offset, length)
        self.data = bytearray()

    # ---------- module ----------

    def module(self, program):
        funcs = [self.function(fn) for fn in program.functions]
        main = self.function_body("main", [], "void", program.main, export=True)

        out = ["(module"]
        for name in sorted(self.imports):
            n_params, has_result = IMPORT_ARITY[name]
            params = " (param" + " i32" * n_params + ")" if n_params else ""
            result = " (result i32)" if has_result else ""
            out.append(f'  (import "env" "{name}" (func $host_{name}{params}{result}))')
        out.append('  (memory (export "memory") 1)')
        if self.data:
            out.append(f'  (data (i32.const {DATA_START}) "{escape(self.data)}")')
        heap = (DATA_START + len(self.data) + 7) // 8 * 8
        out.append(f'  (global (export "heap_base") i32 (i32.const {max(heap, 64)}))')
        out.extend(collect(self.prelude))
        out.extend(funcs)
        out.append(main)
        out.append(")")
        return "\n".join(out) + "\n"

    def function(self, fn):
        params = [p.name for p in fn.params]
        return self.function_body(fn.name, params, fn.ret, fn.body.stmts)

    def function_body(self, name, params, ret, stmts, export=False):
        self.code = []
        self.depth = 2
        self.last_line = None
        for s in stmts:
            self.stmt(s)
        if ret != "void":
            self.emit("unreachable   ;; every path returned already")
        locals_ = []
        for n in collect_locals(stmts):
            if n not in params and n not in locals_:
                locals_.append(n)
        head = f"  (func ${'main' if export else 'fn_' + name}"
        if export:
            head += ' (export "main")'
        head += "".join(f" (param ${p} i32)" for p in params)
        if ret != "void":
            head += " (result i32)"
        lines = [head]
        if locals_:
            lines.append("    " + " ".join(f"(local ${n} i32)" for n in locals_))
        lines.extend(self.code)
        lines.append("  )")
        return "\n".join(lines)

    # ---------- helpers ----------

    def emit(self, text):
        self.code.append("  " * self.depth + text)

    def comment_line(self, node):
        if node.line == self.last_line:
            return
        self.last_line = node.line
        if self.lines and 0 < node.line <= len(self.lines):
            self.emit(f";; {node.line}: {self.lines[node.line - 1].strip()}")

    def string_literal(self, value):
        if value not in self.strings:
            raw = value.encode("utf-8")
            self.strings[value] = (DATA_START + len(self.data), len(raw))
            self.data += raw
        return self.strings[value]

    # ---------- statements ----------

    def stmt(self, s):
        if isinstance(s, (A.Let, A.Assign, A.ExprStmt, A.Return)) and not s.line == 0:
            self.comment_line(s)
        if isinstance(s, (A.Let, A.Assign)):
            self.expr(s.value)
            self.emit(f"local.set ${s.name}")
        elif isinstance(s, A.ExprStmt):
            self.expr(s.expr)
            if s.expr.type not in (None, "void"):
                self.emit("drop")
        elif isinstance(s, A.Return):
            if s.value is not None:
                self.expr(s.value)
            self.emit("return")
        elif isinstance(s, A.Block):
            for x in s.stmts:
                self.stmt(x)
        elif isinstance(s, A.If):
            self.comment_line(s)
            self.expr(s.cond)
            self.emit("if")
            self.depth += 1
            self.stmt(s.then)
            self.depth -= 1
            if s.otherwise is not None:
                self.emit("else")
                self.depth += 1
                self.stmt(s.otherwise)
                self.depth -= 1
            self.emit("end")
        elif isinstance(s, A.While):
            self.comment_line(s)
            self.emit("block            ;; break target: jumps to the END")
            self.depth += 1
            self.emit("loop             ;; continue target: jumps to the START")
            self.depth += 1
            self.expr(s.cond)
            self.emit("i32.eqz")
            self.emit("br_if 1          ;; condition false -> leave the loop")
            self.stmt(s.body)
            self.emit("br 0             ;; back to the top")
            self.depth -= 1
            self.emit("end")
            self.depth -= 1
            self.emit("end")
        else:
            raise TypeError(f"cannot generate code for {s!r}")

    # ---------- expressions ----------

    def expr(self, e):
        if isinstance(e, A.Num):
            self.emit(f"i32.const {e.value}")
        elif isinstance(e, A.Bool):
            self.emit(f"i32.const {1 if e.value else 0}")
        elif isinstance(e, A.Str):
            offset, length = self.string_literal(e.value)
            self.emit(f"i32.const {offset}")
            self.emit(f"i32.const {length}")
            self.call_import("str_lit")
        elif isinstance(e, A.Var):
            self.emit(f"local.get ${e.name}")
        elif isinstance(e, A.Unary):
            if e.op == "-":
                self.emit("i32.const 0")
                self.expr(e.operand)
                self.emit("i32.sub")
            else:
                self.expr(e.operand)
                self.emit("i32.eqz")
        elif isinstance(e, A.BinOp):
            self.expr(e.left)
            self.expr(e.right)
            resolved = getattr(e, "resolved", None)
            if resolved and resolved[1] == "str_concat":
                self.call_import("str_concat")
            elif resolved and resolved[1] == "str_eq":
                self.call_import("str_eq")
                if e.op == "!=":
                    self.emit("i32.eqz")
            else:
                self.emit(ARITH[e.op])
        elif isinstance(e, A.Index):
            self.expr(e.target)
            self.expr(e.index)
            self.call_import("list_get")
        elif isinstance(e, A.Call):
            for a in e.args:
                self.expr(a)
            kind, name = e.resolved
            if kind == "user":
                self.emit(f"call $fn_{name}")
            elif kind == "import":
                self.call_import(name)
            elif kind == "prelude":
                self.prelude.add(name)
                self.emit(f"call ${name}")
            else:
                self.inline(name)
        else:
            raise TypeError(f"cannot generate code for {e!r}")

    def call_import(self, name):
        self.imports.add(name)
        self.emit(f"call $host_{name}")

    def inline(self, key):
        """Built-ins that compile to a few instructions, with no call at all."""
        if key == "width":
            self.emit("i32.load           ;; width is stored at img + 0")
        elif key == "height":
            self.emit("i32.load offset=4  ;; height is stored at img + 4")
        elif key in ("red", "green", "blue"):
            shift = {"red": 0, "green": 8, "blue": 16}[key]
            if shift:
                self.emit(f"i32.const {shift}")
                self.emit("i32.shr_u")
            self.emit("i32.const 255")
            self.emit("i32.and")
        else:
            raise ValueError(key)


def collect_locals(stmts):
    """Every name a `let` declares in a function (one wasm local per name)."""
    names = []

    def walk(s):
        if isinstance(s, A.Let):
            names.append(s.name)
        elif isinstance(s, A.Block):
            for x in s.stmts:
                walk(x)
        elif isinstance(s, A.If):
            walk(s.then)
            if s.otherwise is not None:
                walk(s.otherwise)
        elif isinstance(s, A.While):
            walk(s.body)

    for s in stmts:
        walk(s)
    return names


def escape(data):
    return "".join(chr(b) if 32 <= b < 127 and chr(b) not in '"\\' else f"\\{b:02x}"
                   for b in data)


def generate(program, source=None):
    return CodeGen(source).module(program)
