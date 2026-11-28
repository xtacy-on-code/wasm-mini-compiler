# Mini → WebAssembly Compiler

A compiler for **Mini**, a small C-like language with built-in **image processing**, **web scraping** and an **English-to-code AI front end**. Mini is compiled to **WebAssembly** and run with wasmtime.

Compiler Design mini project, IIT Bhilai:

- Vedant Zala (B24CS054)
- Shivangshu Sarma (B24CS041)
- Toshit Jain (B24CS048)

```mini
// Scrape a page, download every picture on it, and turn each one grayscale.
fn grayscale(img: image) {
    for y in 0..height(img) {
        for x in 0..width(img) {
            let p = get_pixel(img, x, y);
            let g = (red(p) * 30 + green(p) * 59 + blue(p) * 11) / 100;
            set_pixel(img, x, y, rgb(g, g, g));
        }
    }
}

let page = fetch("https://books.toscrape.com/");
let n = 0;
for url in select_attr(page, "article img", "src") {
    let img = load(url);
    grayscale(img);
    save(img, "out/books/" + str(n) + ".png");
    n = n + 1;
}
```

The pixel loop above runs as **compiled WebAssembly**. `get_pixel` and `set_pixel` turn into `i32.load` and `i32.store` instructions on WebAssembly linear memory, so no Python runs per pixel.

## Features

| Area | What it does |
|---|---|
| **Language** | `int bool str image list` types, functions with recursion, `if / else if`, `while`, `for i in a..b`, `for x in list`, indexing, string concatenation |
| **Images** | load from a file **or URL**, read/write pixels, create, copy, save PNG/JPG; filters such as grayscale, sepia, blur and edge detection are written in Mini itself |
| **Web scraping** | `fetch` a URL, `select` with CSS selectors, `select_attr` for links and image URLs (relative URLs are resolved), `save_text` for CSV |
| **AI** | `ask "make the image sepia"` turns English into Mini. Every answer goes through the real compiler, and any errors are sent back to the model until it compiles |
| **Explain** | `explain` turns code back into plain English |
| **Errors** | Rust-style messages with the source line, a caret, a hint and "did you mean"; all errors are reported in one go |
| **Optimisation** | constant folding (`1024 * 768` → `786432`), with 32-bit wrap-around and C-style division |
| **Visibility** | `--tokens --ast --symbols --wat` print every phase; `report` writes an HTML page with all of them |

## Quick start

```bash
pip install -r requirements.txt        # wasmtime, pillow, beautifulsoup4, pytest
python tools/make_assets.py            # sample images for the offline examples

python -m minic run examples/02_control_flow.mini
python -m minic run examples/04_image_filters.mini     # writes out/filters/*.png
python -m minic run examples/07_offline_gallery.mini   # scrape + filter, no internet needed
python -m minic run examples/01_hello.mini --all       # show tokens, AST, symbols, WAT
python -m minic report examples/04_image_filters.mini  # out/report_04_image_filters.html
python -m minic explain examples/03_functions.mini
python -m minic ask "invert the colours of examples/assets/sunset.png" --provider demo --run
python -m pytest -q                                    # 49 tests
```

## Compiler pipeline

```
source.mini
   │  lexer.py      characters → tokens (line/col kept for errors)
   ▼
tokens
   │  parser.py     recursive descent, LL(1) → AST
   ▼
AST
   │  semantic.py   scopes, types, overloads, return paths → typed AST
   ▼
typed AST
   │  lower.py      for → while, constant folding
   ▼
simpler AST
   │  codegen.py    AST → WebAssembly text (WAT) + prelude.py helpers
   ▼
module.wat ──wasmtime──► machine code ──► runs, calls host imports in runtime.py
```

| File | Phase |
|---|---|
| `minic/lexer.py` | Lexical analysis |
| `minic/parser.py`, `astnodes.py` | Syntax analysis ([grammar](docs/grammar.md)) |
| `minic/semantic.py`, `builtins.py` | Semantic analysis: symbol table, type checking |
| `minic/lower.py` | Lowering and constant folding |
| `minic/codegen.py`, `prelude.py` | Code generation to WAT |
| `minic/runtime.py` | Host runtime: memory, strings, images, HTTP, HTML |
| `minic/ai.py`, `explain.py` | English → Mini and Mini → English |
| `minic/errors.py` | Diagnostics |
| `minic/printer.py`, `report.py` | Phase views and the HTML report |

## How values live in WebAssembly

Every Mini value is a single `i32`:

| Mini type | The i32 holds |
|---|---|
| `int` | the number |
| `bool` | 0 or 1 |
| `image` | a **pointer** into linear memory |
| `str`, `list` | a handle to a host object |

An image is a block of linear memory:

```
ptr → [ width : i32 ][ height : i32 ][ pixel 0 ][ pixel 1 ] …
pixel = R | G<<8 | B<<16 | A<<24        address = ptr + 8 + (y*width + x)*4
```

String literals are stored in a data segment. The module exports `heap_base`, and the host allocates images after it, growing memory as needed.

## Built-in functions

| Group | Functions |
|---|---|
| Output | `print(int / str / bool)`, `str(int)`, `save_text(path, text)` |
| Strings & lists | `len`, `contains`, `join(list, sep)`, `xs[i]` |
| Web | `fetch(url)`, `select(html, css)`, `select_attr(html, css, attr)` |
| Images | `load(path_or_url)`, `new_image(w, h)`, `copy`, `save`, `width`, `height` |
| Pixels | `get_pixel(img, x, y)`, `set_pixel(img, x, y, c)`, `rgb(r, g, b)`, `red`, `green`, `blue` |
| Maths | `min`, `max`, `abs` |

Built-ins are compiled in one of three ways: **inline instructions** (`width` is a single `i32.load`), **prelude functions** written in WAT (`get_pixel`, `rgb`), or **host imports** (`fetch`, `load`). Only the ones a program uses end up in the module.

## AI: English → Mini

```
English request ──► LLM ──► Mini code ──► our compiler ──✗ errors──┐
                     ▲                       │                     │
                     └───── "fix these" ◄────┘◄────────────────────┘
                                             ✓ compiles → run
```

The model is never trusted: its code goes through the same lexer, parser and type checker as hand-written code. Compiler errors (with "did you mean") are sent back to it, for up to 3 attempts.

| Provider | Environment variable | Default model |
|---|---|---|
| `gemini` | `GEMINI_API_KEY` | `gemini-flash-latest` |
| `anthropic` | `ANTHROPIC_API_KEY` | `claude-haiku-5-5` |
| `openai` (or any compatible server, e.g. Ollama) | `OPENAI_API_KEY`, optional `OPENAI_BASE_URL` | `gpt-4o-mini` |
| `demo` | none (offline; its first answer contains a deliberate typo so you can see the repair loop) | — |

Choose with `--provider`, `MINI_AI_PROVIDER` or `MINI_AI_MODEL`. With no flag, the first key found is used.

## Error messages

```
error[semantic]: unknown function 'widht'
  --> examples/errors/01_typo.mini:2:9
   |
 2 | let w = widht(img);
   |         ^^^^^
   = help: did you mean 'width'?
```

See `examples/errors/` for one example of each phase: lexical, syntax, semantic, return-path and runtime trap.

## Examples

| File | Shows |
|---|---|
| `01_hello.mini` | strings, `str()`, folding |
| `02_control_flow.mini` | loops, FizzBuzz, Collatz |
| `03_functions.mini` | recursion: factorial, Fibonacci, gcd, primes |
| `04_image_filters.mini` | 7 filters written in Mini → `out/filters/` |
| `05_scrape_quotes.mini` | quotes.toscrape.com → `out/quotes.csv` (needs internet) |
| `06_scrape_and_filter_web.mini` | book covers scraped and turned sepia (needs internet) |
| `07_offline_gallery.mini` | the same pipeline on a local page |

## Tests

`python -m pytest -q` runs 49 tests: language behaviour, every error class, pixel-exact filter checks, scraping over a real local HTTP server, and the AI repair loop with mocked providers.

## Web interface

```bash
python -m minic serve        # opens http://localhost:8000
```

| Screen | What it shows |
|---|---|
| **Playground** | editor with syntax highlighting; every phase live (tokens, syntax tree, symbol table, WebAssembly, English), timings per phase, errors underlined in the code |
| **Image Studio** | pick a sample, a URL or your own image; a filter written in Mini is compiled and run; before/after slider |
| **Scraper** | page + CSS selector → the Mini program is generated and run; image results can be downloaded and filtered in one click |
| **English → Code** | the AI repair loop, live: each attempt, the compiler's verdict, the final run and its English explanation |

The server uses only the Python standard library (`minic/web/server.py`); the page is plain HTML, CSS and JavaScript with no build step.
