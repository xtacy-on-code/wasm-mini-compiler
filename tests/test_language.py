"""Valid programs: compile them, run them, check what they print."""
from helpers import run


def test_arithmetic_and_precedence():
    assert run("print(1 + 2 * 3); print((1 + 2) * 3); print(10 - 3 - 2);") == ["7", "9", "5"]


def test_division_truncates_toward_zero_like_i32():
    assert run("let a = 0 - 7; print(a / 2); print(-7 % 3); print(7 / -2);") == ["-3", "-1", "-3"]


def test_overflow_wraps_at_32_bits():
    assert run("let big = 2147483647; print(big + 1);") == ["-2147483648"]


def test_strings_and_conversion():
    assert run('let n = 5; print("n = " + str(n)); print(len("hello"));') == ["n = 5", "5"]


def test_string_equality():
    assert run('let a = "x"; if (a == "x") { print(1); } if (a != "y") { print(2); }') == ["1", "2"]


def test_if_else_chain():
    src = """
    for x in 1..16 {
        if (x % 15 == 0) { print("FizzBuzz"); }
        else if (x % 3 == 0) { print("Fizz"); }
        else if (x % 5 == 0) { print("Buzz"); }
        else { print(x); }
    }"""
    out = run(src)
    assert out[2] == "Fizz" and out[4] == "Buzz" and out[14] == "FizzBuzz"


def test_while_sum():
    assert run("let s = 0; let i = 1; while (i <= 10) { s = s + i; i = i + 1; } print(s);") == ["55"]


def test_for_range():
    assert run("let s = 0; for i in 1..101 { s = s + i; } print(s);") == ["5050"]


def test_nested_loops_and_scopes():
    src = "let c = 0; for i in 0..4 { for j in 0..3 { let k = i * j; c = c + k; } } print(c);"
    assert run(src) == ["18"]


def test_recursion():
    src = """
    fn fact(n: int) -> int { if (n <= 1) { return 1; } return n * fact(n - 1); }
    fn fib(n: int) -> int { if (n < 2) { return n; } return fib(n - 1) + fib(n - 2); }
    print(fact(10)); print(fib(20));"""
    assert run(src) == ["3628800", "6765"]


def test_functions_declared_after_use_and_bool_return():
    src = """
    print(is_even(4));
    fn is_even(n: int) -> bool { return n % 2 == 0; }"""
    assert run(src) == ["true"]


def test_logic_and_unary():
    assert run("let a = 3; print(a > 1 && a < 5); print(!(a == 3) || false); print(-a);") == \
        ["true", "false", "-3"]


def test_min_max_abs():
    assert run("print(min(3, 9)); print(max(3, 9)); print(abs(0 - 4));") == ["3", "9", "4"]


def test_lists_from_html_and_foreach():
    src = """
    let page = "<ul><li>a</li><li>b</li><li>c</li></ul>";
    let items = select(page, "li");
    print(len(items));
    for it in items { print(it); }
    print(items[1]);
    print(join(items, "-"));"""
    assert run(src) == ["3", "a", "b", "c", "b", "a-b-c"]


def test_contains_is_case_insensitive():
    assert run('print(contains("Hello World", "world"));') == ["true"]
