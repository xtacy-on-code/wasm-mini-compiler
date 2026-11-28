"""Human-readable views of each compiler phase: tokens, AST tree, symbol table."""
from . import astnodes as A


# ---------- tokens ----------

def tokens_table(tokens):
    rows = [("LINE:COL", "KIND", "TEXT")]
    for t in tokens:
        if t.kind != "EOF":
            rows.append((f"{t.line}:{t.col}", t.kind, t.text))
    w = [max(len(r[i]) for r in rows) for i in range(3)]
    return "\n".join(f"{a:<{w[0]}}  {b:<{w[1]}}  {c}" for a, b, c in rows)


# ---------- AST ----------

def label(n):
    t = f" : {n.type}" if isinstance(n, A.Expr) and n.type else ""
    if isinstance(n, A.Program):
        return "Program"
    if isinstance(n, A.FnDecl):
        params = ", ".join(f"{p.name}: {p.type}" for p in n.params)
        ret = "" if n.ret == "void" else f" -> {n.ret}"
        return f"Function {n.name}({params}){ret}"
    if isinstance(n, A.Let):
        return f"Let {n.name}" + (f": {n.declared_type}" if n.declared_type else "")
    if isinstance(n, A.Assign):
        return f"Assign {n.name}"
    if isinstance(n, A.ExprStmt):
        return "Call statement"
    if isinstance(n, A.Block):
        return "Block"
    if isinstance(n, A.If):
        return "If"
    if isinstance(n, A.While):
        return "While"
    if isinstance(n, A.ForRange):
        return f"For {n.var} in range"
    if isinstance(n, A.ForEach):
        return f"For {n.var} in list"
    if isinstance(n, A.Return):
        return "Return"
    if isinstance(n, A.Num):
        return f"Num {n.value}{t}"
    if isinstance(n, A.Str):
        return f"Str {n.value!r}{t}"
    if isinstance(n, A.Bool):
        return f"Bool {str(n.value).lower()}{t}"
    if isinstance(n, A.Var):
        return f"Var {n.name}{t}"
    if isinstance(n, A.Unary):
        return f"Unary {n.op}{t}"
    if isinstance(n, A.BinOp):
        return f"BinOp {n.op}{t}"
    if isinstance(n, A.Call):
        return f"Call {n.name}{t}"
    if isinstance(n, A.Index):
        return f"Index{t}"
    return type(n).__name__


def children(n):
    if isinstance(n, A.Program):
        return list(n.functions) + [("main", n.main)] if n.functions else list(n.main)
    if isinstance(n, A.FnDecl):
        return n.body.stmts
    if isinstance(n, A.Let) or isinstance(n, A.Assign):
        return [n.value]
    if isinstance(n, A.ExprStmt):
        return [n.expr]
    if isinstance(n, A.Block):
        return n.stmts
    if isinstance(n, A.If):
        kids = [("condition", [n.cond]), ("then", n.then.stmts)]
        if n.otherwise is not None:
            other = n.otherwise.stmts if isinstance(n.otherwise, A.Block) else [n.otherwise]
            kids.append(("else", other))
        return kids
    if isinstance(n, A.While):
        return [("condition", [n.cond]), ("body", n.body.stmts)]
    if isinstance(n, A.ForRange):
        return [("from", [n.start]), ("to", [n.end]), ("body", n.body.stmts)]
    if isinstance(n, A.ForEach):
        return [("items", [n.iterable]), ("body", n.body.stmts)]
    if isinstance(n, A.Return):
        return [n.value] if n.value is not None else []
    if isinstance(n, A.Unary):
        return [n.operand]
    if isinstance(n, A.BinOp):
        return [n.left, n.right]
    if isinstance(n, A.Call):
        return n.args
    if isinstance(n, A.Index):
        return [n.target, n.index]
    return []


def ast_tree(root):
    lines = [label(root)]

    def walk(node, prefix):
        kids = children(node)
        for i, kid in enumerate(kids):
            last = i == len(kids) - 1
            branch, cont = ("└── ", "    ") if last else ("├── ", "│   ")
            if isinstance(kid, tuple):            # a named group, e.g. ("then", [...])
                name, items = kid
                lines.append(prefix + branch + name)
                walk(_Group(items), prefix + cont)
            else:
                lines.append(prefix + branch + label(kid))
                walk(kid, prefix + cont)

    walk(root, "")
    return "\n".join(lines)


class _Group:
    def __init__(self, items):
        self.items = items


_old_children = children


def children(n):     # noqa: F811 - groups are plain lists of nodes
    if isinstance(n, _Group):
        return n.items
    return _old_children(n)


# ---------- symbol table ----------

def symbols_table(checker):
    rows = [("FUNCTION", "NAME", "TYPE", "KIND", "SCOPE DEPTH", "LINE")]
    for fn in checker.functions.values():
        params = ", ".join(fn.params)
        rows.append(("(global)", fn.name, f"fn({params}) -> {fn.ret}", "function", "-",
                     str(fn.line)))
    for s in checker.symbols:
        rows.append((s.function, s.name, s.type, s.kind, str(s.depth), str(s.line)))
    w = [max(len(r[i]) for r in rows) for i in range(6)]
    out = []
    for k, r in enumerate(rows):
        out.append("  ".join(f"{c:<{w[i]}}" for i, c in enumerate(r)).rstrip())
        if k == 0:
            out.append("  ".join("-" * w[i] for i in range(6)))
    return "\n".join(out)
