"""Phase 4: transformations on the typed AST, after type checking.

1. Lowering ("desugaring"): `for` loops are rewritten into plain `while`
   loops, so the code generator only has to know one kind of loop.

       for i in a..b { body }
   becomes
       { let i = a; let __end1 = b;
         while (i < __end1) { body  i = i + 1; } }

2. Constant folding: expressions whose value is known at compile time are
   computed now, e.g. `1024 * 768` becomes `786432`.
"""
from . import astnodes as A
from .builtins import LIST_GET

MASK = 0xFFFFFFFF


def wrap32(n):
    """Wrap a Python int to a signed 32-bit value, like WebAssembly's i32."""
    n &= MASK
    return n - (1 << 32) if n >= (1 << 31) else n


def div_trunc(a, b):
    """Integer division rounding toward zero (like i32.div_s), not down."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


class Lowerer:
    def __init__(self, fold=True):
        self.counter = 0
        self.folds = 0
        self.fold = fold

    def fresh(self, base):
        self.counter += 1
        return f"__{base}{self.counter}"

    # ---------- statements ----------

    def lower_program(self, program):
        for fn in program.functions:
            fn.body = self.block(fn.body)
        program.main = [self.stmt(s) for s in program.main]
        return program

    def block(self, b):
        return A.Block([self.stmt(s) for s in b.stmts], line=b.line, col=b.col)

    def stmt(self, s):
        pos = dict(line=s.line, col=s.col, length=s.length)
        if isinstance(s, A.Let):
            s.value = self.expr(s.value)
            return s
        if isinstance(s, A.Assign):
            s.value = self.expr(s.value)
            return s
        if isinstance(s, A.ExprStmt):
            s.expr = self.expr(s.expr)
            return s
        if isinstance(s, A.Return):
            if s.value is not None:
                s.value = self.expr(s.value)
            return s
        if isinstance(s, A.Block):
            return self.block(s)
        if isinstance(s, A.If):
            s.cond = self.expr(s.cond)
            s.then = self.block(s.then)
            if s.otherwise is not None:
                s.otherwise = self.stmt(s.otherwise)
            return s
        if isinstance(s, A.While):
            s.cond = self.expr(s.cond)
            s.body = self.block(s.body)
            return s
        if isinstance(s, A.ForRange):
            return self.lower_range(s, pos)
        if isinstance(s, A.ForEach):
            return self.lower_each(s, pos)
        raise TypeError(s)

    def lower_range(self, s, pos):
        end = self.fresh("end")
        var = lambda: A.Var(s.var, type="int", **pos)
        body = self.block(s.body)
        step = A.Assign(s.var, A.BinOp("+", var(), A.Num(1, type="int"), type="int"), **pos)
        loop = A.While(A.BinOp("<", var(), A.Var(end, type="int"), type="bool"),
                       A.Block(body.stmts + [step]), **pos)
        return A.Block([A.Let(s.var, "int", self.expr(s.start), **pos),
                        A.Let(end, "int", self.expr(s.end), **pos),
                        loop], **pos)

    def lower_each(self, s, pos):
        lst, i, n = self.fresh("list"), self.fresh("i"), self.fresh("n")
        ivar = lambda: A.Var(i, type="int", **pos)
        length = A.Call("len", [A.Var(lst, type="list")], type="int", **pos)
        length.resolved = ("import", "list_len")
        item = A.Index(A.Var(lst, type="list"), ivar(), type="str", **pos)
        item.resolved = LIST_GET
        body = self.block(s.body)
        step = A.Assign(i, A.BinOp("+", ivar(), A.Num(1, type="int"), type="int"), **pos)
        loop = A.While(A.BinOp("<", ivar(), A.Var(n, type="int"), type="bool"),
                       A.Block([A.Let(s.var, "str", item, **pos)] + body.stmts + [step]),
                       **pos)
        return A.Block([A.Let(lst, "list", self.expr(s.iterable), **pos),
                        A.Let(i, "int", A.Num(0, type="int"), **pos),
                        A.Let(n, "int", length, **pos),
                        loop], **pos)

    # ---------- expressions: constant folding ----------

    def expr(self, e):
        if not self.fold:
            return e
        if isinstance(e, A.Unary):
            e.operand = self.expr(e.operand)
            v = e.operand
            if e.op == "-" and isinstance(v, A.Num):
                return self.folded(A.Num(wrap32(-v.value), type="int"), e)
            if e.op == "!" and isinstance(v, A.Bool):
                return self.folded(A.Bool(not v.value, type="bool"), e)
            return e
        if isinstance(e, A.BinOp):
            e.left, e.right = self.expr(e.left), self.expr(e.right)
            return self.fold_binop(e)
        if isinstance(e, A.Call):
            e.args = [self.expr(a) for a in e.args]
            return e
        if isinstance(e, A.Index):
            e.target, e.index = self.expr(e.target), self.expr(e.index)
            return e
        return e

    def folded(self, new, old):
        self.folds += 1
        new.line, new.col, new.length = old.line, old.col, old.length
        if hasattr(old, "resolved"):
            new.resolved = None
        return new

    def fold_binop(self, e):
        l, r, op = e.left, e.right, e.op
        if isinstance(l, A.Num) and isinstance(r, A.Num):
            a, b = l.value, r.value
            if op == "+":
                return self.folded(A.Num(wrap32(a + b), type="int"), e)
            if op == "-":
                return self.folded(A.Num(wrap32(a - b), type="int"), e)
            if op == "*":
                return self.folded(A.Num(wrap32(a * b), type="int"), e)
            if op == "/" and b != 0:
                return self.folded(A.Num(wrap32(div_trunc(a, b)), type="int"), e)
            if op == "%" and b != 0:
                return self.folded(A.Num(wrap32(a - b * div_trunc(a, b)), type="int"), e)
            compare = {"==": a == b, "!=": a != b, "<": a < b, ">": a > b,
                       "<=": a <= b, ">=": a >= b}
            if op in compare:
                return self.folded(A.Bool(compare[op], type="bool"), e)
        if isinstance(l, A.Bool) and isinstance(r, A.Bool):
            table = {"&&": l.value and r.value, "||": l.value or r.value,
                     "==": l.value == r.value, "!=": l.value != r.value}
            if op in table:
                return self.folded(A.Bool(table[op], type="bool"), e)
        if isinstance(l, A.Str) and isinstance(r, A.Str) and op == "+":
            return self.folded(A.Str(l.value + r.value, type="str"), e)
        return e


def lower(program, fold=True):
    """Desugar for-loops and (optionally) fold constants. Returns (program, folds)."""
    lw = Lowerer(fold)
    lw.lower_program(program)
    return program, lw.folds
