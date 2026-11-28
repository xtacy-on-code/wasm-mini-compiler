"""Code -> English: a second back end that walks the AST and writes plain
English instead of WebAssembly. No AI is involved; it is a tree walk, like
code generation, with sentences as the output language.
"""
from . import astnodes as A

OPS = {"+": "plus", "-": "minus", "*": "times", "/": "divided by", "%": "modulo",
       "==": "equals", "!=": "is not equal to", "<": "is less than",
       ">": "is greater than", "<=": "is at most", ">=": "is at least",
       "&&": "and", "||": "or"}

CALLS = {
    "load": "the image loaded from {0}",
    "fetch": "the web page at {0}",
    "select": "the text of every '{1}' element in {0}",
    "select_attr": "the '{2}' of every '{1}' element in {0}",
    "width": "the width of {0}",
    "height": "the height of {0}",
    "get_pixel": "the colour of {0} at ({1}, {2})",
    "rgb": "the colour with red {0}, green {1} and blue {2}",
    "red": "the red part of {0}",
    "green": "the green part of {0}",
    "blue": "the blue part of {0}",
    "copy": "a copy of {0}",
    "len": "the length of {0}",
    "str": "{0} as text",
    "new_image": "a blank {0} by {1} image",
    "abs": "the absolute value of {0}",
    "min": "the smaller of {0} and {1}",
    "max": "the larger of {0} and {1}",
    "contains": "whether {0} contains {1}",
    "join": "{0} joined with {1}",
}

STATEMENT_CALLS = {
    "print": "Print {0}.",
    "save": "Save {0} to the file {1}.",
    "set_pixel": "Set the colour of {0} at ({1}, {2}) to {3}.",
    "save_text": "Write {1} to the file {0}.",
}

TYPES = {"int": "a number", "bool": "true or false", "str": "text", "image": "an image",
         "list": "a list of text", "void": "nothing"}


def bare(e):
    """Text of a literal without quotes (used inside phrases like '... element')."""
    return e.value if isinstance(e, A.Str) else phrase(e)


PREC = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 3, ">": 3, "<=": 3, ">=": 3,
        "+": 4, "-": 4, "*": 5, "/": 5, "%": 5}


def side(child, parent_op, right=False):
    """Bracket a sub-expression when needed so the English keeps the meaning."""
    text = phrase(child)
    if isinstance(child, A.BinOp) and not (child.op == "+" and child.type == "str"):
        if PREC[child.op] < PREC[parent_op] or (right and PREC[child.op] == PREC[parent_op]):
            return f"({text})"
    return text


def phrase(e):
    if isinstance(e, A.Num):
        return str(e.value)
    if isinstance(e, A.Str):
        return f'"{e.value}"'
    if isinstance(e, A.Bool):
        return "true" if e.value else "false"
    if isinstance(e, A.Var):
        return e.name
    if isinstance(e, A.Unary):
        return f"minus {phrase(e.operand)}" if e.op == "-" else f"not {phrase(e.operand)}"
    if isinstance(e, A.BinOp):
        if e.op == "+" and e.type == "str":
            return f"{phrase(e.left)} followed by {phrase(e.right)}"
        return f"{side(e.left, e.op)} {OPS[e.op]} {side(e.right, e.op, right=True)}"
    if isinstance(e, A.Index):
        return f"item {phrase(e.index)} of {phrase(e.target)}"
    if isinstance(e, A.Call):
        if e.name in CALLS:
            args = [bare(a) if e.name in ("select", "select_attr") and i > 0 else phrase(a)
                    for i, a in enumerate(e.args)]
            try:
                return CALLS[e.name].format(*args)
            except IndexError:
                pass
        args = ", ".join(phrase(a) for a in e.args)
        return f"the result of {e.name}({args})"
    return "?"


def explain_stmts(stmts, depth, out):
    pad = "    " * depth
    for s in stmts:
        if isinstance(s, A.Let):
            out.append(f"{pad}Create {s.name} and set it to {phrase(s.value)}.")
        elif isinstance(s, A.Assign):
            out.append(f"{pad}Set {s.name} to {phrase(s.value)}.")
        elif isinstance(s, A.ExprStmt):
            c = s.expr
            if c.name in STATEMENT_CALLS:
                out.append(pad + STATEMENT_CALLS[c.name].format(*[phrase(a) for a in c.args]))
            else:
                args = ", ".join(phrase(a) for a in c.args)
                out.append(f"{pad}Run {c.name}" + (f" on {args}." if args else "."))
        elif isinstance(s, A.Block):
            explain_stmts(s.stmts, depth, out)
        elif isinstance(s, A.If):
            out.append(f"{pad}If {phrase(s.cond)}:")
            explain_stmts(s.then.stmts, depth + 1, out)
            other = s.otherwise
            while isinstance(other, A.If):
                out.append(f"{pad}Otherwise, if {phrase(other.cond)}:")
                explain_stmts(other.then.stmts, depth + 1, out)
                other = other.otherwise
            if other is not None:
                out.append(f"{pad}Otherwise:")
                explain_stmts(other.stmts, depth + 1, out)
        elif isinstance(s, A.While):
            out.append(f"{pad}Repeat while {phrase(s.cond)}:")
            explain_stmts(s.body.stmts, depth + 1, out)
        elif isinstance(s, A.ForRange):
            out.append(f"{pad}For each {s.var} from {phrase(s.start)} up to "
                       f"{phrase(s.end)} (not including it):")
            explain_stmts(s.body.stmts, depth + 1, out)
        elif isinstance(s, A.ForEach):
            out.append(f"{pad}For each {s.var} in {phrase(s.iterable)}:")
            explain_stmts(s.body.stmts, depth + 1, out)
        elif isinstance(s, A.Return):
            out.append(f"{pad}Give back {phrase(s.value)}." if s.value is not None
                       else f"{pad}Stop here.")


def explain(program):
    out = []
    for fn in program.functions:
        if fn.params:
            params = " and ".join(f"{p.name} ({TYPES[p.type]})" for p in fn.params)
            head = f"Function {fn.name} takes {params}"
        else:
            head = f"Function {fn.name} takes nothing"
        head += f" and gives back {TYPES[fn.ret]}:" if fn.ret != "void" else ":"
        out.append(head)
        explain_stmts(fn.body.stmts, 1, out)
        out.append("")
    if program.main:
        out.append("The program:")
        explain_stmts(program.main, 1, out)
    return "\n".join(out)
