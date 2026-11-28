"""Invalid programs: each must be rejected with the right message."""
import pytest

from helpers import errors, run
from minic.compiler import compile_source
from minic.errors import CompileError, CompileErrors
from minic.runtime import MiniRuntimeError, Runtime


def test_unknown_character():
    assert "unexpected character '$'" in errors("let x = 5 $ 3;")[0]


def test_unclosed_string():
    assert "never closed" in errors('let s = "abc;')[0]


def test_missing_semicolon_points_at_end_of_statement():
    with pytest.raises(CompileError) as info:
        compile_source("let x = 5\nprint(x);")
    assert info.value.line == 1 and "missing ';'" in info.value.message


def test_undeclared_variable_with_suggestion():
    with pytest.raises(CompileErrors) as info:
        compile_source("let width2 = 3; print(widht2);")
    e = info.value.errors[0]
    assert "not declared" in e.message and "width2" in e.hint


def test_unknown_function_suggests_builtin():
    with pytest.raises(CompileErrors) as info:
        compile_source('let img = load("x.png"); print(widht(img));')
    assert info.value.errors[0].hint == "did you mean 'width'?"


def test_redeclaration():
    assert "already declared" in errors("let x = 1; let x = 2;")[0]


def test_condition_must_be_bool():
    assert "must be bool" in errors("let x = 1; if (x + 1) { print(x); }")[0]


def test_string_plus_int():
    assert "cannot combine str and int" in errors('let s = "a" + 1;')[0]


def test_division_by_literal_zero():
    assert "division by zero" in errors("print(5 / 0);")[0]


def test_wrong_argument_count_and_type():
    msgs = errors("fn f(a: int) -> int { return a; } print(f(1, 2)); print(f(\"x\"));")
    assert any("takes 1 argument" in m for m in msgs)
    assert any("should be int, got str" in m for m in msgs)


def test_missing_return_path():
    assert "every path" in errors("fn f(n: int) -> int { if (n > 0) { return 1; } }")[0]


def test_return_outside_function():
    assert "only allowed inside a function" in errors("return 1;")[0]


def test_void_used_as_value():
    assert "does not return a value" in errors('let x = print("hi");')[0]


def test_reports_all_errors_at_once():
    assert len(errors("let a = b; let c = d; if (1) { }")) == 3


def test_chained_comparison_is_syntax_error():
    assert "cannot be chained" in errors("print(1 < 2 < 3);")[0]


def test_runtime_divide_by_zero_trap():
    with pytest.raises(MiniRuntimeError, match="divide by zero"):
        Runtime(out=lambda s: None).run(compile_source("let z = 0; print(1 / z);").wat)


def test_list_index_out_of_range():
    with pytest.raises(MiniRuntimeError, match="out of range"):
        run('let xs = select("<p>a</p>", "p"); print(xs[5]);')


def test_double_underscore_names_are_reserved():
    assert "reserved" in errors("let __end1 = 3;")[0]
