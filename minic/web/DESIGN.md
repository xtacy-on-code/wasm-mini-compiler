# Mini UI — design notes

Structure borrowed from dark developer-tool UIs (Linear, Vercel, Raycast): one calm neutral
palette, one accent, 1px dividers instead of heavy cards, monospace for anything the
compiler produced.

| Token | Value | Use |
|---|---|---|
| `--bg` | `#0b0b0d` | page |
| `--panel` | `#111114` | panels |
| `--raised` | `#17171b` | inputs, hovered rows |
| `--line` | `rgba(255,255,255,.08)` | every divider and border |
| `--text` / `--muted` / `--faint` | `#ececf1` / `#8d8f99` / `#5d5f69` | text levels |
| `--accent` | `#8b7cff` | the one accent: primary button, active tab, current phase |
| `--ok` / `--bad` / `--warn` | `#4ade80` / `#f87171` / `#fbbf24` | status only |

- Type: Geist (UI) and Geist Mono (code), vendored in `static/fonts` (SIL OFL).
  Sizes 12 / 13 / 14 / 16 / 22 / 32; code 13px, line height 20px.
- Spacing on a 4px grid; panels use 16px padding; radius 8px (controls 6px).
- Motion: only opacity and transform, 120–220ms, `cubic-bezier(.2,.8,.2,1)`, nothing on
  keyboard actions, all of it off under `prefers-reduced-motion`.
- Syntax colours: keywords accent-tint, types sky, strings mint, numbers amber,
  built-ins blue, comments faint italic.
