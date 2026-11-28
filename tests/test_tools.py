"""The English explainer, constant folding and the phase views."""
from minic.compiler import compile_source
from minic.explain import explain
from minic.printer import ast_tree, symbols_table


def test_explain_reads_like_english():
    c = compile_source("let x = 1; while (x < 4) { print(x * 10); x = x + 1; }")
    text = explain(c.ast)
    assert "Repeat while x is less than 4:" in text
    assert "Print x times 10." in text


def test_constant_folding_happens():
    c = compile_source("print(1024 * 768);")
    assert c.folds == 1 and "i32.const 786432" in c.wat
    c2 = compile_source("print(1024 * 768);", optimize=False)
    assert c2.folds == 0 and "i32.mul" in c2.wat


def test_views_render():
    c = compile_source("fn f(a: int) -> int { return a; } let v = f(2);")
    assert "Function f(a: int) -> int" in ast_tree(c.ast)
    assert "parameter" in symbols_table(c.checker)


def test_only_used_imports_are_emitted():
    wat = compile_source("print(1);").wat
    assert "print_int" in wat and "image_load" not in wat
