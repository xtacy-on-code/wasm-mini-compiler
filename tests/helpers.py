import pytest

from minic.compiler import compile_source
from minic.errors import CompileError, CompileErrors
from minic.runtime import Runtime


def run(source):
    """Compile and run; return the printed lines."""
    out = []
    Runtime(out=out.append).run(compile_source(source).wat)
    return out


def errors(source):
    """Compile, expecting failure; return the error messages."""
    with pytest.raises((CompileError, CompileErrors)) as info:
        compile_source(source)
    e = info.value
    return [x.message for x in e.errors] if isinstance(e, CompileErrors) else [e.message]
