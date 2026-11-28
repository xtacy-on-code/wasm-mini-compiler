"""The compiler driver: runs every phase in order and keeps the results.

    source --lexer--> tokens --parser--> AST --semantic--> typed AST
           --lower--> simpler AST (+ constant folding) --codegen--> WAT
"""
from dataclasses import dataclass, field

from .codegen import generate
from .lexer import tokenize
from .lower import lower
from .parser import parse
from .semantic import check


@dataclass
class Compilation:
    source: str
    tokens: list = field(default_factory=list)
    ast: object = None
    checker: object = None
    wat: str = ""
    folds: int = 0


def compile_source(source, optimize=True):
    """Compile Mini source to WAT. Raises CompileError / CompileErrors on failure."""
    c = Compilation(source)
    c.tokens = tokenize(source)
    c.ast = parse(c.tokens)
    c.checker = check(c.ast)
    # Lower a *copy* so the original AST stays available for printing/explaining.
    fresh = parse(c.tokens)
    check(fresh)
    lowered, c.folds = lower(fresh, fold=optimize)
    c.wat = generate(lowered, source)
    return c
