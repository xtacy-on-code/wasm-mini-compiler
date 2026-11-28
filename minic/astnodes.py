"""Abstract syntax tree node definitions.

Every node keeps `line`, `col` and `length` so later phases can point at
the exact source text in error messages. Expression nodes also get a
`type` field, filled in by the semantic phase (a "typed AST").
"""
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Node:
    line: int = field(default=0, kw_only=True, repr=False)
    col: int = field(default=0, kw_only=True, repr=False)
    length: int = field(default=1, kw_only=True, repr=False)


# ---------- expressions ----------

@dataclass
class Expr(Node):
    type: Optional[str] = field(default=None, kw_only=True, repr=False)


@dataclass
class Num(Expr):
    value: int


@dataclass
class Str(Expr):
    value: str


@dataclass
class Bool(Expr):
    value: bool


@dataclass
class Var(Expr):
    name: str


@dataclass
class Unary(Expr):
    op: str          # "-" or "!"
    operand: Expr


@dataclass
class BinOp(Expr):
    op: str          # + - * / % == != < > <= >= && ||
    left: Expr
    right: Expr


@dataclass
class Call(Expr):
    name: str
    args: List[Expr]


@dataclass
class Index(Expr):
    target: Expr
    index: Expr


# ---------- statements ----------

@dataclass
class Stmt(Node):
    pass


@dataclass
class Let(Stmt):
    name: str
    declared_type: Optional[str]
    value: Expr


@dataclass
class Assign(Stmt):
    name: str
    value: Expr


@dataclass
class ExprStmt(Stmt):
    expr: Expr       # always a Call


@dataclass
class Block(Stmt):
    stmts: List[Stmt]


@dataclass
class If(Stmt):
    cond: Expr
    then: Block
    otherwise: Optional[Stmt] = None     # a Block, or another If for "else if"


@dataclass
class While(Stmt):
    cond: Expr
    body: Block


@dataclass
class ForRange(Stmt):
    var: str
    start: Expr
    end: Expr
    body: Block


@dataclass
class ForEach(Stmt):
    var: str
    iterable: Expr
    body: Block


@dataclass
class Return(Stmt):
    value: Optional[Expr]


# ---------- top level ----------

@dataclass
class Param(Node):
    name: str
    type: str


@dataclass
class FnDecl(Node):
    name: str
    params: List[Param]
    ret: str             # "void" when there is no "-> type"
    body: Block


@dataclass
class Program(Node):
    functions: List[FnDecl]
    main: List[Stmt]     # top-level statements become the main function
