"""Phase 2: syntax analysis (tokens -> abstract syntax tree).

A hand-written recursive-descent parser: one method per grammar rule.
The grammar is LL(1): every statement can be chosen by looking at a single
token, and repetition is written as loops instead of left recursion.
See docs/grammar.md for the full grammar.
"""
from . import astnodes as A
from .errors import CompileError

TYPES = {"int", "bool", "str", "image", "list"}
RELOPS = {"EQ": "==", "NE": "!=", "LT": "<", "GT": ">", "LE": "<=", "GE": ">="}


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    # ---------- helpers ----------

    def peek(self, offset=0):
        return self.tokens[min(self.pos + offset, len(self.tokens) - 1)]

    def at(self, *kinds):
        return self.peek().kind in kinds

    def advance(self):
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def expect(self, kind, what):
        tok = self.peek()
        if tok.kind != kind and kind == "SEMI" and self.pos > 0:
            # point just after the previous token: that is where ';' is missing
            prev = self.tokens[self.pos - 1]
            raise CompileError("syntax", "missing ';' at the end of this statement",
                               prev.line, prev.col + len(prev.text), 1,
                               "every statement ends with ';'")
        if tok.kind != kind:
            found = "end of file" if tok.kind == "EOF" else f"'{tok.text}'"
            raise CompileError("syntax", f"expected {what}, found {found}",
                               tok.line, tok.col, max(1, len(tok.text)))
        return self.advance()

    @staticmethod
    def place(node, tok):
        node.line, node.col, node.length = tok.line, tok.col, max(1, len(tok.text))
        return node

    # ---------- program ----------

    def parse_program(self):
        functions, main = [], []
        while not self.at("EOF"):
            if self.at("FN"):
                functions.append(self.parse_fn())
            else:
                main.append(self.parse_stmt())
        return A.Program(functions, main, line=1, col=1)

    # fn_decl -> "fn" ID "(" params? ")" ( "->" type )? block
    def parse_fn(self):
        self.expect("FN", "'fn'")
        name = self.expect("ID", "a function name")
        self.expect("LPAREN", "'('")
        params = []
        if not self.at("RPAREN"):
            params.append(self.parse_param())
            while self.at("COMMA"):
                self.advance()
                params.append(self.parse_param())
        self.expect("RPAREN", "')'")
        ret = "void"
        if self.at("ARROW"):
            self.advance()
            ret = self.parse_type()
        body = self.parse_block()
        return self.place(A.FnDecl(name.text, params, ret, body), name)

    # param -> ID ":" type
    def parse_param(self):
        name = self.expect("ID", "a parameter name")
        self.expect("COLON", "':' and a type")
        return self.place(A.Param(name.text, self.parse_type()), name)

    def parse_type(self):
        tok = self.expect("ID", "a type")
        if tok.text not in TYPES:
            raise CompileError("syntax", f"unknown type '{tok.text}'", tok.line, tok.col,
                               len(tok.text), "types are: " + ", ".join(sorted(TYPES)))
        return tok.text

    # block -> "{" stmt* "}"
    def parse_block(self):
        open_tok = self.expect("LBRACE", "'{'")
        stmts = []
        while not self.at("RBRACE"):
            if self.at("EOF"):
                raise CompileError("syntax", "this '{' is never closed",
                                   open_tok.line, open_tok.col, 1, "add a matching '}'")
            stmts.append(self.parse_stmt())
        self.advance()
        return self.place(A.Block(stmts), open_tok)

    # ---------- statements ----------

    def parse_stmt(self):
        tok = self.peek()
        if tok.kind == "LET":
            return self.parse_let()
        if tok.kind == "ID":
            return self.parse_id_stmt()
        if tok.kind == "IF":
            return self.parse_if()
        if tok.kind == "WHILE":
            return self.parse_while()
        if tok.kind == "FOR":
            return self.parse_for()
        if tok.kind == "RETURN":
            return self.parse_return()
        if tok.kind == "FN":
            raise CompileError("syntax", "functions can only be declared at the top level",
                               tok.line, tok.col, 2)
        found = "end of file" if tok.kind == "EOF" else f"'{tok.text}'"
        raise CompileError("syntax", f"expected a statement, found {found}",
                           tok.line, tok.col, max(1, len(tok.text)))

    # "let" ID ( ":" type )? "=" expr ";"
    def parse_let(self):
        self.advance()
        name = self.expect("ID", "a variable name")
        declared = None
        if self.at("COLON"):
            self.advance()
            declared = self.parse_type()
        self.expect("ASSIGN", "'='")
        value = self.parse_expr()
        self.expect("SEMI", "';'")
        return self.place(A.Let(name.text, declared, value), name)

    # ID ( "=" expr | "(" args? ")" ) ";"   (left-factored, so still LL(1))
    def parse_id_stmt(self):
        name = self.advance()
        if self.at("ASSIGN"):
            self.advance()
            value = self.parse_expr()
            self.expect("SEMI", "';'")
            return self.place(A.Assign(name.text, value), name)
        if self.at("LPAREN"):
            call = self.finish_call(name)
            self.expect("SEMI", "';'")
            return self.place(A.ExprStmt(call), name)
        tok = self.peek()
        raise CompileError("syntax", f"expected '=' or '(' after '{name.text}'",
                           tok.line, tok.col, max(1, len(tok.text)))

    # "if" "(" expr ")" block ( "else" ( block | if ) )?
    def parse_if(self):
        tok = self.advance()
        self.expect("LPAREN", "'(' after 'if'")
        cond = self.parse_expr()
        self.expect("RPAREN", "')'")
        then = self.parse_block()
        otherwise = None
        if self.at("ELSE"):
            self.advance()
            otherwise = self.parse_if() if self.at("IF") else self.parse_block()
        return self.place(A.If(cond, then, otherwise), tok)

    # "while" "(" expr ")" block
    def parse_while(self):
        tok = self.advance()
        self.expect("LPAREN", "'(' after 'while'")
        cond = self.parse_expr()
        self.expect("RPAREN", "')'")
        return self.place(A.While(cond, self.parse_block()), tok)

    # "for" ID "in" expr ( ".." expr )? block
    def parse_for(self):
        tok = self.advance()
        var = self.expect("ID", "a loop variable")
        self.expect("IN", "'in'")
        first = self.parse_expr()
        if self.at("DOTDOT"):
            self.advance()
            end = self.parse_expr()
            node = A.ForRange(var.text, first, end, self.parse_block())
        else:
            node = A.ForEach(var.text, first, self.parse_block())
        return self.place(node, tok)

    # "return" expr? ";"
    def parse_return(self):
        tok = self.advance()
        value = None if self.at("SEMI") else self.parse_expr()
        self.expect("SEMI", "';'")
        return self.place(A.Return(value), tok)

    # ---------- expressions (one level per precedence) ----------

    def parse_expr(self):
        return self.parse_or()

    def binary_level(self, next_level, ops):
        node = next_level()
        while self.peek().kind in ops:
            tok = self.advance()
            right = next_level()
            node = self.place(A.BinOp(ops[tok.kind], node, right), tok)
        return node

    def parse_or(self):
        return self.binary_level(self.parse_and, {"OR": "||"})

    def parse_and(self):
        return self.binary_level(self.parse_cmp, {"AND": "&&"})

    # cmp -> arith ( relop arith )?    (comparisons do not chain)
    def parse_cmp(self):
        node = self.parse_arith()
        if self.peek().kind in RELOPS:
            tok = self.advance()
            right = self.parse_arith()
            node = self.place(A.BinOp(RELOPS[tok.kind], node, right), tok)
            if self.peek().kind in RELOPS:
                bad = self.peek()
                raise CompileError("syntax", "comparisons cannot be chained", bad.line,
                                   bad.col, len(bad.text), "use && to combine them")
        return node

    def parse_arith(self):
        return self.binary_level(self.parse_term, {"PLUS": "+", "MINUS": "-"})

    def parse_term(self):
        return self.binary_level(self.parse_unary,
                                 {"STAR": "*", "SLASH": "/", "PERCENT": "%"})

    # unary -> ("-" | "!") unary | postfix
    def parse_unary(self):
        if self.at("MINUS", "NOT"):
            tok = self.advance()
            return self.place(A.Unary(tok.text, self.parse_unary()), tok)
        return self.parse_postfix()

    # postfix -> primary ( "[" expr "]" )*
    def parse_postfix(self):
        node = self.parse_primary()
        while self.at("LBRACKET"):
            tok = self.advance()
            index = self.parse_expr()
            self.expect("RBRACKET", "']'")
            node = self.place(A.Index(node, index), tok)
        return node

    def parse_primary(self):
        tok = self.peek()
        if tok.kind == "NUM":
            self.advance()
            return self.place(A.Num(tok.value), tok)
        if tok.kind == "STR":
            self.advance()
            return self.place(A.Str(tok.value), tok)
        if tok.kind in ("TRUE", "FALSE"):
            self.advance()
            return self.place(A.Bool(tok.kind == "TRUE"), tok)
        if tok.kind == "ID":
            self.advance()
            if self.at("LPAREN"):
                return self.finish_call(tok)
            return self.place(A.Var(tok.text), tok)
        if tok.kind == "LPAREN":
            self.advance()
            node = self.parse_expr()
            self.expect("RPAREN", "')'")
            return node
        found = "end of file" if tok.kind == "EOF" else f"'{tok.text}'"
        raise CompileError("syntax", f"expected a value, found {found}",
                           tok.line, tok.col, max(1, len(tok.text)))

    # args -> expr ( "," expr )*
    def finish_call(self, name_tok):
        self.expect("LPAREN", "'('")
        args = []
        if not self.at("RPAREN"):
            args.append(self.parse_expr())
            while self.at("COMMA"):
                self.advance()
                args.append(self.parse_expr())
        self.expect("RPAREN", "')' to close the call")
        return self.place(A.Call(name_tok.text, args), name_tok)


def parse(tokens):
    return Parser(tokens).parse_program()
