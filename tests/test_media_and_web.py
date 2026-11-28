"""Images and web scraping, including over real HTTP (a local test server)."""
import functools
import http.server
import os
import threading

import pytest
from PIL import Image

from helpers import run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "examples", "site")


@pytest.fixture
def tiny_png(tmp_path):
    path = tmp_path / "in.png"
    img = Image.new("RGB", (4, 3))
    for x in range(4):
        for y in range(3):
            img.putpixel((x, y), (x * 60, y * 100, 30))
    img.save(path)
    return str(path)


@pytest.fixture(scope="module")
def server():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=SITE)
    handler.log_message = lambda *a: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_image_size_and_pixels(tiny_png):
    src = f"""
    let img = load("{tiny_png}");
    print(width(img)); print(height(img));
    let p = get_pixel(img, 3, 2);
    print(red(p)); print(green(p)); print(blue(p));"""
    assert run(src) == ["4", "3", "180", "200", "30"]


def test_get_pixel_clamps_to_edges(tiny_png):
    src = f'let img = load("{tiny_png}"); print(red(get_pixel(img, 99, -5)));'
    assert run(src) == ["180"]


def test_grayscale_filter_writes_file(tiny_png, tmp_path):
    out = tmp_path / "gray.png"
    src = f"""
    fn gray(img: image) {{
        for y in 0..height(img) {{ for x in 0..width(img) {{
            let p = get_pixel(img, x, y);
            let g = (red(p) + green(p) + blue(p)) / 3;
            set_pixel(img, x, y, rgb(g, g, g));
        }} }}
    }}
    let img = load("{tiny_png}");
    gray(img);
    save(img, "{out}");"""
    run(src)
    r, g, b, _ = Image.open(out).getpixel((3, 2))
    assert r == g == b == (180 + 200 + 30) // 3


def test_rgb_clamps_channels():
    assert run("let c = rgb(300, -20, 128); print(red(c)); print(green(c)); print(blue(c));") \
        == ["255", "0", "128"]


def test_new_image_and_copy(tmp_path):
    src = """
    let a = new_image(5, 5);
    set_pixel(a, 2, 2, rgb(10, 20, 30));
    let b = copy(a);
    set_pixel(a, 2, 2, rgb(0, 0, 0));
    print(red(get_pixel(b, 2, 2)));"""
    assert run(src) == ["10"]


def test_scrape_local_file():
    src = f"""
    let page = fetch("{SITE}/index.html");
    print(select(page, "title")[0]);
    print(len(select(page, ".card .title")));"""
    assert run(src) == ["Mini Art Gallery", "4"]


def test_scrape_over_http_and_resolve_relative_image_urls(server):
    src = f"""
    let page = fetch("{server}/index.html");
    let pics = select_attr(page, ".card img", "src");
    print(pics[0]);
    let img = load(pics[0]);
    print(width(img));"""
    out = run(src)
    assert out[0] == f"{server}/img/art1.png"
    assert out[1] == "400"


def test_examples_run_offline():
    for name in ("01_hello", "02_control_flow", "03_functions", "07_offline_gallery"):
        with open(os.path.join(ROOT, "examples", name + ".mini")) as f:
            source = f.read()
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            assert run(source)
        finally:
            os.chdir(cwd)
