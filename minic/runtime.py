"""The host runtime: runs a compiled module with wasmtime.

WebAssembly is sandboxed. It cannot print, open files or use the network
on its own; it can only call the functions the host gives it ("imports").
This module is that host. It provides printing, strings and lists,
image loading and saving, and web scraping.

  * Images are copied INTO WebAssembly memory, so the compiled program can
    read and write pixels with plain loads and stores (fast).
  * Strings, lists and web pages stay on the host side; WebAssembly holds
    an integer handle to each one, like a file descriptor.
"""
import io
import os
import struct
import urllib.parse
import urllib.request

from wasmtime import Engine, Linker, Module, Store, Trap, WasmtimeError

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) MiniCompiler/1.0 (student project)"
PAGE = 65536


class MiniRuntimeError(Exception):
    pass


def is_url(s):
    return s.startswith("http://") or s.startswith("https://")


class Runtime:
    def __init__(self, out=print, max_image_side=1024, timeout=20):
        self.out = out
        self.max_side = max_image_side
        self.timeout = timeout
        self.objects = [None]       # handle 0 is never used
        self.bases = {}             # handle of a fetched page -> its URL or path
        self.soups = {}             # handle -> parsed HTML (cached)
        self.literals = {}          # (offset, length) -> handle
        self.saved = []             # files written by the program
        self.loaded = []            # images the program loaded
        self.notes = []             # messages for the user (e.g. image resized)
        self.pending = None

    # ---------- running ----------

    def run(self, wat):
        engine = Engine()
        self.store = Store(engine)
        module = Module(engine, wat)
        linker = Linker(engine)
        for imp in module.imports:
            fn = getattr(self, "host_" + imp.name, None)
            if fn is None:
                raise MiniRuntimeError(f"the runtime has no function '{imp.name}'")
            linker.define_func("env", imp.name, imp.type, self.guard(fn))
        instance = linker.instantiate(self.store, module)
        exports = instance.exports(self.store)
        self.memory = exports["memory"]
        self.heap = exports["heap_base"].value(self.store)
        try:
            exports["main"](self.store)
        except (WasmtimeError, Trap) as e:
            if self.pending is not None:
                raise MiniRuntimeError(str(self.pending)) from None
            raise MiniRuntimeError(trap_message(e)) from None
        return self

    def guard(self, fn):
        """Remember a host error so it can be reported cleanly after the trap."""
        def wrapper(*args):
            try:
                return fn(*args)
            except Exception as e:      # noqa: BLE001 - reported to the user
                self.pending = e
                raise
        return wrapper

    # ---------- memory ----------

    def alloc(self, nbytes):
        ptr = (self.heap + 7) // 8 * 8
        self.heap = ptr + nbytes
        need = (self.heap + PAGE - 1) // PAGE
        have = self.memory.size(self.store)
        if need > have:
            self.memory.grow(self.store, need - have)
        return ptr

    def read(self, ptr, n):
        return bytes(self.memory.read(self.store, ptr, ptr + n))

    def write(self, ptr, data):
        self.memory.write(self.store, data, ptr)

    # ---------- objects (strings, lists) ----------

    def new(self, obj):
        self.objects.append(obj)
        return len(self.objects) - 1

    def get(self, handle, kind):
        if not (0 < handle < len(self.objects)):
            raise MiniRuntimeError(f"invalid {kind} handle {handle}")
        return self.objects[handle]

    # ---------- output and strings ----------

    def host_print_int(self, n):
        self.out(str(n))

    def host_print_str(self, h):
        self.out(self.get(h, "string"))

    def host_print_bool(self, b):
        self.out("true" if b else "false")

    def host_str_lit(self, offset, length):
        key = (offset, length)
        if key not in self.literals:
            self.literals[key] = self.new(self.read(offset, length).decode("utf-8"))
        return self.literals[key]

    def host_int_to_str(self, n):
        return self.new(str(n))

    def host_str_concat(self, a, b):
        return self.new(self.get(a, "string") + self.get(b, "string"))

    def host_str_eq(self, a, b):
        return int(self.get(a, "string") == self.get(b, "string"))

    def host_str_len(self, h):
        return len(self.get(h, "string"))

    def host_str_contains(self, a, b):
        return int(self.get(b, "string").lower() in self.get(a, "string").lower())

    def host_save_text(self, path_h, text_h):
        path = self.get(path_h, "string")
        make_parent(path)
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.get(text_h, "string"))
        self.saved.append(path)

    # ---------- lists ----------

    def host_list_len(self, h):
        return len(self.get(h, "list"))

    def host_list_get(self, h, i):
        items = self.get(h, "list")
        if not 0 <= i < len(items):
            raise MiniRuntimeError(f"list index {i} is out of range (the list has "
                                   f"{len(items)} item(s))")
        return self.new(items[i])

    def host_list_join(self, h, sep_h):
        return self.new(self.get(sep_h, "string").join(self.get(h, "list")))

    # ---------- web scraping ----------

    def download(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read(), resp.geturl(), resp.headers.get_content_charset()
        except Exception as e:     # noqa: BLE001
            raise MiniRuntimeError(f"could not download {url}: {e}") from None

    def host_fetch(self, url_h):
        src = self.get(url_h, "string")
        if is_url(src):
            data, final_url, charset = self.download(src)
            html = data.decode(charset or "utf-8", errors="replace")
            base = final_url
        else:
            if not os.path.exists(src):
                raise MiniRuntimeError(f"no such file: {src}")
            with open(src, encoding="utf-8", errors="replace") as f:
                html = f.read()
            base = src
        h = self.new(html)
        self.bases[h] = base
        return h

    def soup(self, h):
        if h not in self.soups:
            from bs4 import BeautifulSoup
            self.soups[h] = BeautifulSoup(self.get(h, "page"), "html.parser")
        return self.soups[h]

    def css(self, h, css_h):
        css = self.get(css_h, "string")
        try:
            return self.soup(h).select(css)
        except Exception as e:     # noqa: BLE001
            raise MiniRuntimeError(f"bad CSS selector '{css}': {e}") from None

    def host_select(self, h, css_h):
        return self.new([el.get_text(" ", strip=True) for el in self.css(h, css_h)])

    def host_select_attr(self, h, css_h, attr_h):
        attr = self.get(attr_h, "string")
        base = self.bases.get(h)
        values = []
        for el in self.css(h, css_h):
            v = el.get(attr)
            if v:
                values.append(resolve(base, v) if attr in ("src", "href") else v)
        return self.new(values)

    # ---------- images ----------

    def image_bytes(self, src):
        if is_url(src):
            data, _, _ = self.download(src)
            return data
        if not os.path.exists(src):
            raise MiniRuntimeError(f"no such image file: {src}")
        with open(src, "rb") as f:
            return f.read()

    def store_image(self, w, h, pixels):
        ptr = self.alloc(8 + w * h * 4)
        self.write(ptr, struct.pack("<ii", w, h) + pixels)
        return ptr

    def host_image_load(self, src_h):
        from PIL import Image
        src = self.get(src_h, "string")
        self.loaded.append(src)
        try:
            img = Image.open(io.BytesIO(self.image_bytes(src))).convert("RGBA")
        except MiniRuntimeError:
            raise
        except Exception as e:     # noqa: BLE001
            raise MiniRuntimeError(f"{src} is not an image I can read ({e})") from None
        if max(img.size) > self.max_side:
            old = img.size
            img.thumbnail((self.max_side, self.max_side))
            self.notes.append(f"resized {src} from {old[0]}x{old[1]} to "
                              f"{img.size[0]}x{img.size[1]}")
        return self.store_image(img.size[0], img.size[1], img.tobytes())

    def host_image_new(self, w, h):
        if not (0 < w <= 4096 and 0 < h <= 4096):
            raise MiniRuntimeError(f"new_image({w}, {h}): size must be 1 to 4096")
        return self.store_image(w, h, bytes([0, 0, 0, 255]) * (w * h))

    def image_header(self, ptr):
        return struct.unpack("<ii", self.read(ptr, 8))

    def host_image_copy(self, ptr):
        w, h = self.image_header(ptr)
        return self.store_image(w, h, self.read(ptr + 8, w * h * 4))

    def host_image_save(self, ptr, path_h):
        from PIL import Image
        path = self.get(path_h, "string")
        w, h = self.image_header(ptr)
        img = Image.frombytes("RGBA", (w, h), self.read(ptr + 8, w * h * 4))
        if path.lower().endswith((".jpg", ".jpeg")):
            img = img.convert("RGB")
        make_parent(path)
        img.save(path)
        self.saved.append(path)


def resolve(base, link):
    if base is None or is_url(link):
        return link
    if is_url(base):
        return urllib.parse.urljoin(base, link)
    return os.path.normpath(os.path.join(os.path.dirname(base), link))


def make_parent(path):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def trap_message(e):
    text = str(e)
    for line in text.splitlines():
        if "wasm trap:" in line:
            return "runtime error: " + line.split("wasm trap:", 1)[1].strip()
    return "runtime error: " + text.splitlines()[0]
