"""Runtime helpers written directly in WebAssembly (WAT).

These are emitted into the module only when the program uses them.
Images live in WebAssembly linear memory with this layout:

    img + 0 : width   (i32)
    img + 4 : height  (i32)
    img + 8 : pixels, 4 bytes each (R, G, B, A), row by row

A colour is one i32: R | G << 8 | B << 16 | A << 24, which is exactly how
the 4 pixel bytes look when loaded as a little-endian i32. So reading a
pixel is a single `i32.load`, with no host call.
"""

PRELUDE = {
    "rt_get_pixel": ("""
  (func $rt_get_pixel (param $img i32) (param $x i32) (param $y i32) (result i32)
    (local $w i32) (local $h i32)
    local.get $img
    i32.load
    local.set $w
    local.get $img
    i32.load offset=4
    local.set $h
    ;; clamp x and y to the image, so filters can read past the edges
    local.get $x
    i32.const 0
    local.get $x
    i32.const 0
    i32.gt_s
    select
    local.set $x
    local.get $x
    local.get $w
    i32.const 1
    i32.sub
    local.get $x
    local.get $w
    i32.lt_s
    select
    local.set $x
    local.get $y
    i32.const 0
    local.get $y
    i32.const 0
    i32.gt_s
    select
    local.set $y
    local.get $y
    local.get $h
    i32.const 1
    i32.sub
    local.get $y
    local.get $h
    i32.lt_s
    select
    local.set $y
    ;; address = img + 8 + (y * w + x) * 4
    local.get $img
    local.get $y
    local.get $w
    i32.mul
    local.get $x
    i32.add
    i32.const 4
    i32.mul
    i32.add
    i32.load offset=8)""", []),

    "rt_set_pixel": ("""
  (func $rt_set_pixel (param $img i32) (param $x i32) (param $y i32) (param $c i32)
    (local $w i32)
    local.get $img
    i32.load
    local.set $w
    ;; ignore writes outside the image
    local.get $x
    i32.const 0
    i32.lt_s
    local.get $y
    i32.const 0
    i32.lt_s
    i32.or
    local.get $x
    local.get $w
    i32.ge_s
    i32.or
    local.get $y
    local.get $img
    i32.load offset=4
    i32.ge_s
    i32.or
    if
      return
    end
    local.get $img
    local.get $y
    local.get $w
    i32.mul
    local.get $x
    i32.add
    i32.const 4
    i32.mul
    i32.add
    local.get $c
    i32.store offset=8)""", []),

    "rt_min": ("""
  (func $rt_min (param $a i32) (param $b i32) (result i32)
    local.get $a
    local.get $b
    local.get $a
    local.get $b
    i32.lt_s
    select)""", []),

    "rt_max": ("""
  (func $rt_max (param $a i32) (param $b i32) (result i32)
    local.get $a
    local.get $b
    local.get $a
    local.get $b
    i32.gt_s
    select)""", []),

    "rt_abs": ("""
  (func $rt_abs (param $a i32) (result i32)
    local.get $a
    i32.const 0
    local.get $a
    i32.sub
    local.get $a
    i32.const 0
    i32.ge_s
    select)""", []),

    "rt_clamp255": ("""
  (func $rt_clamp255 (param $v i32) (result i32)
    local.get $v
    i32.const 255
    call $rt_min
    i32.const 0
    call $rt_max)""", ["rt_min", "rt_max"]),

    "rt_rgb": ("""
  (func $rt_rgb (param $r i32) (param $g i32) (param $b i32) (result i32)
    ;; clamp each channel to 0..255, then pack with alpha = 255
    local.get $r
    call $rt_clamp255
    local.get $g
    call $rt_clamp255
    i32.const 8
    i32.shl
    i32.or
    local.get $b
    call $rt_clamp255
    i32.const 16
    i32.shl
    i32.or
    i32.const -16777216
    i32.or)""", ["rt_clamp255"]),
}


def collect(names):
    """Return the prelude functions needed for `names`, dependencies included."""
    needed, order = set(), []

    def visit(n):
        if n in needed:
            return
        needed.add(n)
        for dep in PRELUDE[n][1]:
            visit(dep)
        order.append(n)

    for n in sorted(names):
        visit(n)
    return [PRELUDE[n][0] for n in order]
