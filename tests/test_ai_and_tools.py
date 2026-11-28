"""The AI loop, the English explainer, constant folding and the phase views."""
import minic.ai as ai
from minic.compiler import compile_source
from minic.explain import explain
from minic.printer import ast_tree, symbols_table


def test_demo_ai_repairs_its_mistake():
    log = []
    result = ai.ask("make it black and white", provider="demo", say=log.append)
    assert result is not None and result.attempts == 2
    assert any("REJECTED" in line for line in log)
    assert "did you mean 'width'?" in "\n".join(log)


def test_ai_gives_up_after_max_attempts(monkeypatch):
    monkeypatch.setitem(ai.PROVIDERS, "bad", lambda messages, model: "```mini\nlet x = ;\n```")
    assert ai.ask("anything", provider="bad", attempts=2, say=lambda s: None) is None


def test_errors_are_sent_back_to_the_model(monkeypatch):
    seen = []

    def fake(messages, model):
        seen.append(messages)
        if len(messages) == 1:
            return "```mini\nprint(y);\n```"
        return "```mini\nlet y = 1;\nprint(y);\n```"

    monkeypatch.setitem(ai.PROVIDERS, "fake", fake)
    result = ai.ask("print one", provider="fake", say=lambda s: None)
    assert result.attempts == 2
    assert "'y' is not declared" in seen[1][-1]["content"]


def test_provider_reply_parsing(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    replies = {
        "generativelanguage": {"candidates": [{"content": {"parts": [{"text": "G"}]}}]},
        "anthropic": {"content": [{"type": "text", "text": "A"}]},
        "openai": {"choices": [{"message": {"content": "O"}}]},
    }

    def fake_post(url, body, headers):
        return next(v for k, v in replies.items() if k in url)

    monkeypatch.setattr(ai, "post_json", fake_post)
    msgs = [{"role": "user", "content": "hi"}]
    assert ai.call_gemini(msgs, "m") == "G"
    assert ai.call_anthropic(msgs, "m") == "A"
    assert ai.call_openai(msgs, "m") == "O"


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
