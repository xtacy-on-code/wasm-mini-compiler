"""English -> Mini, with the compiler as the safety net.

An AI model writes a Mini program from an English request. The AI can make
mistakes, so its code goes through our lexer, parser and type checker
before anything runs. If the compiler finds errors, the error messages are
sent back to the model, which tries again (up to 3 attempts):

    English --> AI --> Mini code --> our compiler --ok--> WebAssembly
                 ^                        |
                 '---- error messages ----'

Providers (set an API key in the environment):
    gemini     GEMINI_API_KEY
    anthropic  ANTHROPIC_API_KEY
    openai     OPENAI_API_KEY (+ OPENAI_BASE_URL for any OpenAI-compatible API)
    demo       no key needed: offline canned answers, for showing the loop
Optional: MINI_AI_PROVIDER to pick one, MINI_AI_MODEL to pick a model.
"""
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from .builtins import BUILTINS
from .compiler import compile_source
from .errors import CompileError, CompileErrors

DEFAULT_MODELS = {
    "gemini": "gemini-flash-latest",
    "anthropic": "claude-haiku-5-5",
    "openai": "gpt-4o-mini",
}


def language_reference():
    lines = []
    for name, overloads in BUILTINS.items():
        for s in overloads:
            ret = "" if s.ret == "void" else f" -> {s.ret}"
            lines.append(f"  {name}({', '.join(s.params)}){ret}   // {s.doc}")
    return "\n".join(lines)


SYSTEM = f"""You write programs in Mini, a small C-like language. Reply with ONE
program inside a ```mini code block and nothing else.

Mini rules:
- Types: int, bool, str, image, list (a list of strings).
- Variables: `let name = value;` then `name = value;`. Declare before use.
  A name cannot be declared twice while it is visible.
- Functions: `fn name(a: int, img: image) -> int {{ ... return ...; }}`.
  Leave out `-> type` if it returns nothing. Functions see only their
  parameters and their own variables (there are no global variables).
- Top-level statements run as the main program.
- Control flow: if (cond) {{ }} else if (cond) {{ }} else {{ }}, while (cond) {{ }},
  for i in 0..n {{ }} (n excluded), for item in some_list {{ }}.
- Conditions must be bool. Operators: + - * / % == != < > <= >= && || ! and unary -.
- `+` joins two strings. Use str(n) to turn a number into a string.
- list items: xs[i] (a str); len(xs) for the length.
- Colours are ints: build one with rgb(r, g, b) (each clamped to 0-255);
  read parts with red(c), green(c), blue(c).
- Comments start with //. Every statement ends with ;

Built-in functions:
{language_reference()}

If no image is given, use "examples/assets/sunset.png".
Save output images under "out/ai/".

Example:
```mini
fn grayscale(img: image) {{
    for y in 0..height(img) {{
        for x in 0..width(img) {{
            let p = get_pixel(img, x, y);
            let g = (red(p) + green(p) + blue(p)) / 3;
            set_pixel(img, x, y, rgb(g, g, g));
        }}
    }}
}}
let img = load("examples/assets/sunset.png");
grayscale(img);
save(img, "out/ai/gray.png");
print("saved out/ai/gray.png");
```
"""


@dataclass
class AskResult:
    source: str
    compilation: object
    attempts: int


# ---------- providers ----------

def post_json(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise RuntimeError(f"AI request failed ({e.code}): {detail}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"AI request failed: {e.reason}") from None


def call_gemini(messages, model):
    contents = [{"role": "model" if m["role"] == "assistant" else "user",
                 "parts": [{"text": m["content"]}]} for m in messages]
    data = post_json(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        {"system_instruction": {"parts": [{"text": SYSTEM}]}, "contents": contents,
         "generationConfig": {"temperature": 0.2}},
        {"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def call_anthropic(messages, model):
    data = post_json("https://api.anthropic.com/v1/messages",
                     {"model": model, "max_tokens": 2000, "system": SYSTEM,
                      "messages": messages},
                     {"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                      "anthropic-version": "2023-06-01"})
    return "".join(b.get("text", "") for b in data["content"])


def call_openai(messages, model):
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    data = post_json(f"{base}/chat/completions",
                     {"model": model, "temperature": 0.2,
                      "messages": [{"role": "system", "content": SYSTEM}] + messages},
                     {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"})
    return data["choices"][0]["message"]["content"]


# Offline "demo" provider: canned programs so the repair loop can be shown
# without internet. Its first answer deliberately contains a typo.
DEMO_PROGRAMS = {
    "gray": ("grayscale", "(red(p) * 30 + green(p) * 59 + blue(p) * 11) / 100",
             "rgb(g, g, g)"),
    "black and white": ("grayscale", "(red(p) * 30 + green(p) * 59 + blue(p) * 11) / 100",
                        "rgb(g, g, g)"),
    "invert": ("invert", "0", "rgb(255 - red(p), 255 - green(p), 255 - blue(p))"),
    "negative": ("invert", "0", "rgb(255 - red(p), 255 - green(p), 255 - blue(p))"),
    "warm": ("warm", "0", "rgb(red(p) + 40, green(p) + 10, blue(p) - 30)"),
    "old": ("old_film", "(red(p) + green(p) + blue(p)) / 3", "rgb(g + 40, g + 20, g - 10)"),
}


def demo_program(request, fixed):
    text = request.lower()
    for key, (name, g_expr, colour) in DEMO_PROGRAMS.items():
        if key in text:
            break
    else:
        name, g_expr, colour = DEMO_PROGRAMS["gray"]
    w = "width" if fixed else "widht"
    return f"""```mini
// {request}
fn {name}(img: image) {{
    for y in 0..height(img) {{
        for x in 0..{w}(img) {{
            let p = get_pixel(img, x, y);
            let g = {g_expr};
            set_pixel(img, x, y, {colour});
        }}
    }}
}}

let img = load("examples/assets/sunset.png");
{name}(img);
save(img, "out/ai/{name}.png");
print("saved out/ai/{name}.png");
```"""


def call_demo(messages, model):
    request = messages[0]["content"]
    return demo_program(request, fixed=len(messages) > 1)


PROVIDERS = {"gemini": call_gemini, "anthropic": call_anthropic, "openai": call_openai,
             "demo": call_demo}


def pick_provider(name=None):
    name = name or os.environ.get("MINI_AI_PROVIDER")
    if name:
        return name
    for p, key in (("gemini", "GEMINI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY"),
                   ("openai", "OPENAI_API_KEY")):
        if os.environ.get(key):
            return p
    return "demo"


def extract_code(reply):
    m = re.search(r"```(?:mini)?\s*\n(.*?)```", reply, re.S)
    return (m.group(1) if m else reply).strip() + "\n"


# ---------- the loop ----------

def ask(request, provider=None, attempts=3, say=print, model=None, events=None):
    """English -> Mini. `events`, if given, receives one dict per step (for the web UI)."""
    emit = events or (lambda e: None)
    provider = pick_provider(provider)
    if provider not in PROVIDERS:
        say(f"unknown provider '{provider}'; choose from {', '.join(PROVIDERS)}")
        return None
    model = model or os.environ.get("MINI_AI_MODEL") or DEFAULT_MODELS.get(provider, "")
    call = PROVIDERS[provider]
    messages = [{"role": "user", "content": request}]
    say(f"Request: {request}")
    say(f"AI: {provider}" + (f" ({model})" if provider != "demo" else
                             " (offline canned answers)"))

    for attempt in range(1, attempts + 1):
        say(f"\n--- attempt {attempt}: asking the AI ---")
        emit({"type": "asking", "attempt": attempt, "provider": provider})
        try:
            reply = call(messages, model)
        except (RuntimeError, KeyError, IndexError) as e:
            say(f"AI error: {e}")
            emit({"type": "ai_error", "message": str(e)})
            return None
        source = extract_code(reply)
        say(source.rstrip())
        emit({"type": "code", "attempt": attempt, "source": source})
        try:
            compilation = compile_source(source)
        except (CompileError, CompileErrors) as e:
            report = e.format(source, "ai.mini")
            say("\n--- compiler: REJECTED ---")
            say(report)
            emit({"type": "rejected", "attempt": attempt, "report": report,
                  "retrying": attempt < attempts})
            if attempt < attempts:
                say("--- sending the errors back to the AI ---")
            messages += [
                {"role": "assistant", "content": reply},
                {"role": "user", "content": "The Mini compiler rejected that program:\n\n"
                                            f"{report}\n\nFix it and reply with the whole "
                                            "corrected program."},
            ]
            continue
        say(f"\n--- compiler: ACCEPTED on attempt {attempt} ---")
        emit({"type": "accepted", "attempt": attempt})
        return AskResult(source, compilation, attempt)

    say(f"\nThe AI could not produce a valid program in {attempts} attempts.")
    emit({"type": "gave_up", "attempts": attempts})
    return None
