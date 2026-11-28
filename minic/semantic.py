"""Phase 3: semantic analysis.

Walks the AST with a *scoped symbol table* (a stack of dictionaries) and
checks that the program makes sense:

  * every variable is declared before use, and never declared twice
  * every operator, condition, assignment and call has the right types
  * function calls match their signature (number and types of arguments)
  * a function that returns a value does so on every path

It labels every expression with its type (a "typed AST") and collects ALL
errors instead of stopping at the first one.
"""
from dataclasses import dataclass

from . import astnodes as A
from .builtins import BUILTINS, LIST_GET, STR_CONCAT, STR_EQ
from .errors import CompileError, CompileErrors, suggest

VALUE_TYPES = {"int", "bool", "str", "image", "list"}


@dataclass
class Symbol:
    name: str
    type: str
    kind: str        # "variable", "parameter" or "loop variable"
    function: str    # which function it belongs to ("main" for top level)
    depth: int       # 0 = function level, 1+ = nested blocks
    line: int


@dataclass
class FnInfo:
    name: str
    params: list     # list of types
    ret: str
    line: int


class Checker:
    def __init__(self):
        self.errors = []
        self.functions = {}
        self.scopes = []
        self.symbols = []      # every symbol ever declared, for the symbol table view
        self.current_fn = None

    # ---------- errors ----------

    def error(self, node, message, hint=None):
        self.errors.append(CompileError("semantic", message, node.line, node.col,
                                        node.length, hint))

    # ---------- scopes ----------

    def push(self):
        self.scopes.append({})

    def pop(self):
        self.scopes.pop()

    def lookup(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def visible_names(self):
        return {n for scope in self.scopes for n in scope}

    def declare(self, node, name, type_, kind):
        existing = self.lookup(name)
        if existing:
            self.error(node, f"'{name}' is already declared",
                       f"it was declared on line {existing.line}; pick another name")
            return
        sym = Symbol(name, type_, kind, self.current_fn.name if self.current_fn else "main",
                     len(self.scopes) - 1, node.line)
        self.scopes[-1][name] = sym
        self.symbols.append(sym)

    # ---------- program ----------

    def check_program(self, program):
        # pass 1: collect every function signature, so functions can call
        # each other in any order (and recursively)
        for fn in program.functions:
            if fn.name in BUILTINS:
                self.error(fn, f"'{fn.name}' is a built-in function and cannot be redefined")
            elif fn.name in self.functions:
                self.error(fn, f"function '{fn.name}' is defined twice")
            else:
                self.functions[fn.name] = FnInfo(fn.name, [p.type for p in fn.params],
                                                 fn.ret, fn.line)

        # pass 2: check each function body
        for fn in program.functions:
            self.current_fn = fn
            self.push()
            for p in fn.params:
                self.declare(p, p.name, p.type, "parameter")
            self.check_block_items(fn.body.stmts)
            self.pop()
            if fn.ret != "void" and not returns(fn.body):
                self.error(fn, f"function '{fn.name}' does not return a value on every path",
                           f"add 'return ...;' so every path returns {article(fn.ret)}")

        # the top-level statements form 'main'
        self.current_fn = None
        self.push()
        self.check_block_items(program.main)
        self.pop()

        if self.errors:
            raise CompileErrors(self.errors)
        return self

    # ---------- statements ----------

    def check_block_items(self, stmts):
        for s in stmts:
            self.check_stmt(s)

    def check_block(self, block):
        self.push()
        self.check_block_items(block.stmts)
        self.pop()

    def check_stmt(self, s):
        if isinstance(s, A.Let):
            t = self.check_expr(s.value)
            if t == "void":
                self.error(s.value, "this call does not return a value")
                t = None
            if s.declared_type and t and t != s.declared_type:
                self.error(s.value, f"'{s.name}' is declared as {s.declared_type} "
                                    f"but the value is {t}")
            self.declare(s, s.name, s.declared_type or t or "?", "variable")

        elif isinstance(s, A.Assign):
            sym = self.lookup(s.name)
            t = self.check_expr(s.value)
            if not sym:
                self.error(s, f"'{s.name}' is not declared",
                           suggest(s.name, self.visible_names()) or
                           f"declare it first with 'let {s.name} = ...;'")
            elif t and sym.type != "?" and t != sym.type:
                self.error(s.value, f"cannot assign {t} to '{s.name}', which is {sym.type}")

        elif isinstance(s, A.ExprStmt):
            self.check_expr(s.expr, allow_void=True)

        elif isinstance(s, A.Block):
            self.check_block(s)

        elif isinstance(s, A.If):
            self.expect_bool(s.cond, "if")
            self.check_block(s.then)
            if s.otherwise:
                self.check_stmt(s.otherwise)

        elif isinstance(s, A.While):
            self.expect_bool(s.cond, "while")
            self.check_block(s.body)

        elif isinstance(s, A.ForRange):
            for e in (s.start, s.end):
                t = self.check_expr(e)
                if t and t != "int":
                    self.error(e, f"a range needs int bounds, got {t}")
            self.push()
            self.declare(s, s.var, "int", "loop variable")
            self.check_block(s.body)
            self.pop()

        elif isinstance(s, A.ForEach):
            t = self.check_expr(s.iterable)
            if t and t != "list":
                self.error(s.iterable, f"can only loop over a list or a range, got {t}",
                           "for a range use: for i in 0..n { ... }")
            self.push()
            self.declare(s, s.var, "str", "loop variable")
            self.check_block(s.body)
            self.pop()

        elif isinstance(s, A.Return):
            if self.current_fn is None:
                self.error(s, "'return' is only allowed inside a function")
                return
            want = self.current_fn.ret
            if s.value is None:
                if want != "void":
                    self.error(s, f"'{self.current_fn.name}' must return {article(want)}")
            else:
                t = self.check_expr(s.value)
                if want == "void":
                    self.error(s.value, f"'{self.current_fn.name}' does not return a value",
                               f"declare it as 'fn {self.current_fn.name}(...) -> {t}'")
                elif t and t != want:
                    self.error(s.value, f"'{self.current_fn.name}' must return {want}, got {t}")

    def expect_bool(self, cond, keyword):
        t = self.check_expr(cond)
        if t and t != "bool":
            self.error(cond, f"'{keyword}' condition must be bool, got {t}",
                       "use a comparison like x > 0")

    # ---------- expressions ----------

    def check_expr(self, e, allow_void=False):
        t = self.type_of(e)
        if t == "void" and not allow_void:
            self.error(e, f"'{e.name}' does not return a value, so it cannot be used here")
            t = None
        e.type = t
        return t

    def type_of(self, e):
        if isinstance(e, A.Num):
            return "int"
        if isinstance(e, A.Str):
            return "str"
        if isinstance(e, A.Bool):
            return "bool"

        if isinstance(e, A.Var):
            sym = self.lookup(e.name)
            if not sym:
                hint = suggest(e.name, self.visible_names())
                if e.name in self.functions or e.name in BUILTINS:
                    hint = f"'{e.name}' is a function; call it with ( )"
                self.error(e, f"'{e.name}' is not declared", hint)
                return None
            return None if sym.type == "?" else sym.type

        if isinstance(e, A.Unary):
            t = self.check_expr(e.operand)
            want = "int" if e.op == "-" else "bool"
            if t and t != want:
                self.error(e, f"'{e.op}' needs {want}, got {t}")
                return None
            return want

        if isinstance(e, A.BinOp):
            return self.type_of_binop(e)

        if isinstance(e, A.Index):
            t = self.check_expr(e.target)
            i = self.check_expr(e.index)
            if t and t != "list":
                self.error(e, f"only lists can be indexed, got {t}")
            if i and i != "int":
                self.error(e.index, f"a list index must be int, got {i}")
            e.resolved = LIST_GET
            return "str"

        if isinstance(e, A.Call):
            return self.type_of_call(e)

        raise TypeError(f"unknown expression {e!r}")

    def type_of_binop(self, e):
        lt = self.check_expr(e.left)
        rt = self.check_expr(e.right)
        op = e.op
        e.resolved = None
        if lt is None or rt is None:
            # an error was already reported inside; still give the result type
            return "bool" if op in ("==", "!=", "<", ">", "<=", ">=", "&&", "||") else lt or rt

        if op == "+" and lt == rt == "str":
            e.resolved = STR_CONCAT
            return "str"
        if op in ("+", "-", "*", "/", "%"):
            if lt == rt == "int":
                if op in ("/", "%") and isinstance(e.right, A.Num) and e.right.value == 0:
                    self.error(e.right, "division by zero")
                return "int"
            hint = "use str(n) to turn a number into a string" if "str" in (lt, rt) else None
            self.error(e, f"'{op}' cannot combine {lt} and {rt}", hint)
            return None
        if op in ("==", "!="):
            if lt != rt:
                self.error(e, f"cannot compare {lt} with {rt}")
            elif lt == "str":
                e.resolved = STR_EQ
            elif lt not in ("int", "bool"):
                self.error(e, f"{lt} values cannot be compared")
            return "bool"
        if op in ("<", ">", "<=", ">="):
            if lt != "int" or rt != "int":
                self.error(e, f"'{op}' needs two ints, got {lt} and {rt}")
            return "bool"
        if op in ("&&", "||"):
            if lt != "bool" or rt != "bool":
                self.error(e, f"'{op}' needs two bools, got {lt} and {rt}")
            return "bool"
        raise ValueError(op)

    def type_of_call(self, e):
        arg_types = [self.check_expr(a) for a in e.args]

        if e.name in self.functions:
            fn = self.functions[e.name]
            if len(e.args) != len(fn.params):
                self.error(e, f"'{e.name}' takes {len(fn.params)} argument(s), "
                              f"got {len(e.args)}")
            else:
                for arg, got, want in zip(e.args, arg_types, fn.params):
                    if got and got != want:
                        self.error(arg, f"argument of '{e.name}' should be {want}, got {got}")
            e.resolved = ("user", e.name)
            return fn.ret

        if e.name in BUILTINS:
            overloads = BUILTINS[e.name]
            if None in arg_types:
                e.resolved = overloads[0].impl
                return overloads[0].ret
            for s in overloads:
                if list(s.params) == arg_types:
                    e.resolved = s.impl
                    return s.ret
            options = " or ".join(f"{e.name}({', '.join(s.params)})" for s in overloads)
            self.error(e, f"no version of '{e.name}' takes ({', '.join(arg_types)})",
                       f"expected {options}")
            return overloads[0].ret

        hint = suggest(e.name, list(self.functions) + list(BUILTINS))
        self.error(e, f"unknown function '{e.name}'", hint)
        return None


def article(t):
    return ("an " if t[0] in "aeiou" else "a ") + t


def returns(stmt):
    """Does this statement return on every path? (simple control-flow analysis)"""
    if isinstance(stmt, A.Return):
        return True
    if isinstance(stmt, A.Block):
        return any(returns(s) for s in stmt.stmts)
    if isinstance(stmt, A.If):
        return stmt.otherwise is not None and returns(stmt.then) and returns(stmt.otherwise)
    return False


def check(program):
    """Type-check a program. Returns the Checker (symbols + functions) or raises."""
    return Checker().check_program(program)
