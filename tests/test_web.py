"""The web UI's backend: every phase comes back as JSON-ready data."""
from minic.web.server import compile_and_run


def test_compile_and_run_returns_every_phase():
    r = compile_and_run("fn sq(n: int) -> int { return n * n; } print(sq(7));")
    assert r["ok"] and r["output"] == ["49"]
    assert r["tokens"][0] == {"line": 1, "col": 1, "kind": "FN", "text": "fn"}
    assert "Function sq" in r["ast"] and r["symbols"][0]["name"] == "sq"
    assert "(module" in r["wat"] and r["wasm_bytes"] > 0
    assert set(r["timings"]) == {"lexer", "parser", "semantic", "lowering", "codegen", "run"}


def test_errors_come_back_structured():
    r = compile_and_run("print(widht);")
    assert not r["ok"] and r["errors"][0]["line"] == 1
    assert "not declared" in r["errors"][0]["message"]


def test_runtime_trap_is_reported():
    r = compile_and_run("let z = 0; print(1 / z);")
    assert r["ok"] and "divide by zero" in r["runtime_error"]
