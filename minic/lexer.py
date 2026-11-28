"""Phase 1: lexical analysis (source text -> tokens).

The lexer scans left to right and always takes the longest match
("maximal munch"), so `<=` is one token, not `<` followed by `=`.
Every token records its line and column for error messages.
"""
from dataclasses import dataclass

from .errors import CompileError

KEYWORDS = {
    "let": "LET", "fn": "FN", "return": "RETURN", "if": "IF", "else": "ELSE",
    "while": "WHILE", "for": "FOR", "in": "IN", "true": "TRUE", "false": "FALSE",
}

# Two-character operators are listed first so they win over one-character ones.
OPERATORS = [
    ("==", "EQ"), ("!=", "NE"), ("<=", "LE"), (">=", "GE"), ("&&", "AND"),
    ("||", "OR"), ("->", "ARROW"), ("..", "DOTDOT"),
    ("+", "PLUS"), ("-", "MINUS"), ("*", "STAR"), ("/", "SLASH"), ("%", "PERCENT"),
    ("=", "ASSIGN"), ("<", "LT"), (">", "GT"), ("!", "NOT"),
    ("(", "LPAREN"), (")", "RPAREN"), ("{", "LBRACE"), ("}", "RBRACE"),
    ("[", "LBRACKET"), ("]", "RBRACKET"), (",", "COMMA"), (";", "SEMI"), (":", "COLON"),
]

ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}

INT_MAX = 2**31 - 1


@dataclass
class Token:
    kind: str      # e.g. "ID", "NUM", "STR", "LET", "PLUS", "EOF"
    text: str      # the lexeme as written in the source
    line: int
    col: int
    value: object = None   # int for NUM, decoded str for STR

    def __repr__(self):
        return f"{self.kind}({self.text!r})@{self.line}:{self.col}"


def tokenize(source):
    tokens = []
    i, line, col = 0, 1, 1
    n = len(source)

    def error(msg, length=1, hint=None):
        raise CompileError("lexical", msg, line, col, length, hint)

    while i < n:
        ch = source[i]

        # whitespace and newlines
        if ch == "\n":
            i, line, col = i + 1, line + 1, 1
            continue
        if ch in " \t\r":
            i, col = i + 1, col + 1
            continue

        # comments: // to end of line
        if source.startswith("//", i):
            while i < n and source[i] != "\n":
                i += 1
            continue

        start_col = col

        # numbers
        if ch.isdigit():
            j = i
            while j < n and source[j].isdigit():
                j += 1
            text = source[i:j]
            value = int(text)
            if value > INT_MAX:
                error(f"number {text} does not fit in 32 bits", len(text),
                      f"the largest int is {INT_MAX}")
            tokens.append(Token("NUM", text, line, start_col, value))
            col += j - i
            i = j
            continue

        # identifiers and keywords
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (source[j].isalnum() or source[j] == "_"):
                j += 1
            text = source[i:j]
            if text.startswith("__"):
                error(f"names starting with '__' are reserved", len(text),
                      "the compiler uses them for hidden variables")
            tokens.append(Token(KEYWORDS.get(text, "ID"), text, line, start_col))
            col += j - i
            i = j
            continue

        # string literals with escapes
        if ch == '"':
            j = i + 1
            chars = []
            while True:
                if j >= n or source[j] == "\n":
                    error("string is never closed", 1, 'add a closing "')
                c = source[j]
                if c == '"':
                    break
                if c == "\\":
                    if j + 1 < n and source[j + 1] in ESCAPES:
                        chars.append(ESCAPES[source[j + 1]])
                        j += 2
                        continue
                    error("unknown escape sequence", 2, r'use \n, \t, \" or \\')
                chars.append(c)
                j += 1
            text = source[i:j + 1]
            tokens.append(Token("STR", text, line, start_col, "".join(chars)))
            col += j + 1 - i
            i = j + 1
            continue

        # operators and punctuation (longest match first)
        for op, kind in OPERATORS:
            if source.startswith(op, i):
                tokens.append(Token(kind, op, line, start_col))
                i += len(op)
                col += len(op)
                break
        else:
            error(f"unexpected character '{ch}'")

    tokens.append(Token("EOF", "", line, col))
    return tokens
