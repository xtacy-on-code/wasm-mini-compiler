"""Compiler diagnostics.

Every error carries the phase that found it, a line and column, and an
optional hint. `format` prints it Rust-style, with the source line and a
caret under the problem:

    error[semantic]: 'widht' is not declared
      --> filter.mini:3:13
       |
     3 |     let w = widht(img);
       |             ^^^^^
       = help: did you mean 'width'?
"""
import difflib


class CompileError(Exception):
    def __init__(self, phase, message, line=None, col=None, length=1, hint=None):
        super().__init__(message)
        self.phase = phase
        self.message = message
        self.line = line
        self.col = col
        self.length = max(1, length)
        self.hint = hint

    def format(self, source=None, filename="<input>"):
        out = [f"error[{self.phase}]: {self.message}"]
        if self.line is not None:
            out.append(f"  --> {filename}:{self.line}:{self.col}")
            lines = source.splitlines() if source else []
            if 1 <= self.line <= len(lines):
                code = lines[self.line - 1]
                gutter = str(self.line)
                pad = " " * len(gutter)
                out.append(f" {pad} |")
                out.append(f" {gutter} | {code}")
                out.append(f" {pad} | {' ' * (self.col - 1)}{'^' * self.length}")
        if self.hint:
            out.append(f"   = help: {self.hint}")
        return "\n".join(out)

    def __str__(self):
        where = f" (line {self.line}:{self.col})" if self.line else ""
        return f"{self.phase} error{where}: {self.message}"


class CompileErrors(Exception):
    """Several errors found in one pass (the type checker reports them all)."""

    def __init__(self, errors):
        super().__init__(f"{len(errors)} error(s)")
        self.errors = errors

    def format(self, source=None, filename="<input>"):
        parts = [e.format(source, filename) for e in self.errors]
        parts.append(f"\n{len(self.errors)} error(s) found.")
        return "\n\n".join(parts)


def suggest(name, candidates):
    """Return a 'did you mean' hint for a misspelt name, or None."""
    close = difflib.get_close_matches(name, list(candidates), n=1, cutoff=0.6)
    return f"did you mean '{close[0]}'?" if close else None
