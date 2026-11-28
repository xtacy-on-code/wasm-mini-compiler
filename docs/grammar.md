# Mini grammar

The parser is hand-written recursive descent. The grammar is **LL(1)**: one token of look-ahead always picks the rule.

## Programs and functions

```
program    → ( fn_decl | stmt )* EOF
fn_decl    → "fn" ID "(" params? ")" ( "->" type )? block
params     → param ( "," param )*
param      → ID ":" type
type       → "int" | "bool" | "str" | "image" | "list"
block      → "{" stmt* "}"
```

Functions can sit anywhere in the file and can be called before they are declared. The checker reads all signatures before it checks any function body.

## Statements

```
stmt       → let_stmt | id_stmt | if_stmt | while_stmt | for_stmt
           | return_stmt | block
let_stmt   → "let" ID ( ":" type )? "=" expr ";"
id_stmt    → ID ( "=" expr | call_rest ) ";"         // left-factored
if_stmt    → "if" "(" expr ")" block ( "else" ( if_stmt | block ) )?
while_stmt → "while" "(" expr ")" block
for_stmt   → "for" ID "in" ( expr ".." expr | expr ) block
return_stmt→ "return" expr? ";"
```

`id_stmt` is **left-factored**: an assignment `x = …` and a call `f(…)` both start with `ID`, so the parser reads the ID first and only then decides based on `=` or `(`.

`for` has two forms. Both are lowered to `while` after type checking:

| Form | Meaning |
|---|---|
| `for i in a..b { }` | i = a, a+1, …, b-1 (end is evaluated once) |
| `for item in xs { }` | each element of a `list` |

## Expressions (lowest to highest precedence)

```
expr       → or
or         → and ( "||" and )*
and        → cmp ( "&&" cmp )*
cmp        → arith ( ( "==" | "!=" | "<" | "<=" | ">" | ">=" ) arith )?   // no chaining
arith      → term ( ( "+" | "-" ) term )*
term       → unary ( ( "*" | "/" | "%" ) unary )*
unary      → ( "-" | "!" ) unary | postfix
postfix    → primary ( "[" expr "]" )*
primary    → NUM | STRING | "true" | "false" | ID call_rest? | "(" expr ")"
call_rest  → "(" ( expr ( "," expr )* )? ")"
```

Each level becomes one function, and every `*` loop builds the tree to the left. That makes `a - b - c` parse as `(a - b) - c`. Comparisons are not chained, so `1 < x < 9` is a syntax error with a hint.

## Tokens

| Kind | Examples |
|---|---|
| Keywords | `let fn return if else while for in true false` |
| Identifiers | `[A-Za-z_][A-Za-z0-9_]*` (the type names are identifiers, checked by the parser) |
| Numbers | `0`, `42`; must fit in 32 bits |
| Strings | `"hi\n"`, escapes `\n \t \" \\` |
| Operators | `+ - * / % ! = == != < <= > >= && \|\| -> ..` |
| Punctuation | `( ) { } [ ] , ; :` |
| Comments | `// to end of line` |
