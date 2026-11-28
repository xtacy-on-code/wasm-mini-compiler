"""The built-in function table.

Each built-in has one or more typed signatures (overloads). The type checker
picks the overload that matches the argument types, and the code generator
uses its `impl` to decide what to emit:

  ("import", name)   call a host function provided by the runtime
  ("prelude", name)  call a helper written in WebAssembly, emitted into the module
  ("inline", key)    emit a few instructions directly, no call at all
"""
from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class Signature:
    params: Tuple[str, ...]
    ret: str
    impl: Tuple[str, str]
    doc: str = ""


def sig(params, ret, impl, doc=""):
    return Signature(tuple(params), ret, impl, doc)


BUILTINS = {
    # ---- output and strings ----
    "print": [
        sig(["int"], "void", ("import", "print_int"), "print a number"),
        sig(["str"], "void", ("import", "print_str"), "print a string"),
        sig(["bool"], "void", ("import", "print_bool"), "print true/false"),
    ],
    "str": [sig(["int"], "str", ("import", "int_to_str"), "convert a number to a string")],
    "len": [
        sig(["str"], "int", ("import", "str_len"), "length of a string"),
        sig(["list"], "int", ("import", "list_len"), "number of items in a list"),
    ],
    "contains": [sig(["str", "str"], "bool", ("import", "str_contains"),
                     "does the first string contain the second?")],
    "join": [sig(["list", "str"], "str", ("import", "list_join"),
                 "join list items with a separator")],
    "save_text": [sig(["str", "str"], "void", ("import", "save_text"),
                      "save_text(path, text): write text to a file")],

    # ---- web scraping ----
    "fetch": [sig(["str"], "str", ("import", "fetch"),
                  "download a web page (or read a local HTML file)")],
    "select": [sig(["str", "str"], "list", ("import", "select"),
                   "select(html, css): text of every matching element")],
    "select_attr": [sig(["str", "str", "str"], "list", ("import", "select_attr"),
                        "select_attr(html, css, attr): an attribute of every match, "
                        "links resolved to full URLs")],

    # ---- images ----
    "load": [sig(["str"], "image", ("import", "image_load"),
                 "load an image from a URL or a file")],
    "new_image": [sig(["int", "int"], "image", ("import", "image_new"),
                      "new_image(w, h): a blank black image")],
    "copy": [sig(["image"], "image", ("import", "image_copy"), "duplicate an image")],
    "save": [sig(["image", "str"], "void", ("import", "image_save"),
                 "save(img, path): write a PNG/JPG file")],
    "width": [sig(["image"], "int", ("inline", "width"), "image width in pixels")],
    "height": [sig(["image"], "int", ("inline", "height"), "image height in pixels")],
    "get_pixel": [sig(["image", "int", "int"], "int", ("prelude", "rt_get_pixel"),
                      "colour at (x, y); out-of-range reads use the nearest edge")],
    "set_pixel": [sig(["image", "int", "int", "int"], "void", ("prelude", "rt_set_pixel"),
                      "set the colour at (x, y); out-of-range writes are ignored")],
    "rgb": [sig(["int", "int", "int"], "int", ("prelude", "rt_rgb"),
                "pack red, green, blue (each clamped to 0-255) into one colour")],
    "red": [sig(["int"], "int", ("inline", "red"), "red part of a colour")],
    "green": [sig(["int"], "int", ("inline", "green"), "green part of a colour")],
    "blue": [sig(["int"], "int", ("inline", "blue"), "blue part of a colour")],

    # ---- maths ----
    "min": [sig(["int", "int"], "int", ("prelude", "rt_min"), "smaller of two numbers")],
    "max": [sig(["int", "int"], "int", ("prelude", "rt_max"), "larger of two numbers")],
    "abs": [sig(["int"], "int", ("prelude", "rt_abs"), "absolute value")],
}

# Operators on strings and lists are also host calls.
STR_CONCAT = ("import", "str_concat")
STR_EQ = ("import", "str_eq")
LIST_GET = ("import", "list_get")

# Wasm-level types of every host import (all values are i32 in WebAssembly).
IMPORT_ARITY = {}
for _overloads in BUILTINS.values():
    for _s in _overloads:
        if _s.impl[0] == "import":
            IMPORT_ARITY[_s.impl[1]] = (len(_s.params), _s.ret != "void")
IMPORT_ARITY["str_concat"] = (2, True)
IMPORT_ARITY["str_eq"] = (2, True)
IMPORT_ARITY["list_get"] = (2, True)
IMPORT_ARITY["str_lit"] = (2, True)     # (offset, length) of a literal in the data segment
