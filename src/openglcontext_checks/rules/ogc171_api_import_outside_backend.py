"""OGC171: a graphics API imported outside a backend."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import TYPE_CHECKING

from ..findings import Finding
from .base import Invalid, Rule, snippet

if TYPE_CHECKING:
    from ..engine import Module

#: The top-level packages that bind a graphics API.
API_PACKAGES = frozenset({'OpenGL', 'wgpu'})


class ApiImportOutsideBackend(Rule):
    """An import of `OpenGL` or `wgpu` in a module held to the API boundary.

    A library that is to run on more than one graphics API keeps every call
    to one API in its backend packages. A module that imports a binding
    anywhere else ties the library to that API, and a second backend cannot
    replace it without changing that module.

    Reported, in modules in the `boundary` scope: `import OpenGL`,
    `import OpenGL.GL`, `from OpenGL import GL`, `from OpenGL.GL import
    shaders`, and the same forms for `wgpu`, at module level, in a function, in
    a `try` or under `if TYPE_CHECKING:`. A call naming the module as a
    string literal is the same import: `importlib.import_module('OpenGL.GL')`,
    `import_module('wgpu')` and `__import__('wgpu')`. A relative import is
    never one. Each statement or call is reported once, naming every API it
    imports.

    Not reported: a module name that is not a literal (`import_module(name)`),
    an import function reached by another name (`from importlib import
    import_module as load`), an API read from another module's namespace
    (`from lib.compat import GL`), and a package that only binds the API, such
    as `OpenGL_accelerate`. Where the boundary matters at run time, a test
    that imports the library with the API refused finds what this rule cannot.

    The backend packages are exempted with `per-file-ignores`, and so is each
    module that still imports an API, listed one per line so that the list
    shrinks as modules move. Applications built on the library are outside the
    scope and import what they like.

    Use instead: call the API through the library's own interface, and put
    the call in the backend module that implements it.
    """

    code = 'OGC171'
    name = 'API import outside a backend'
    scope = 'boundary'
    nodes = (ast.Import, ast.ImportFrom, ast.Call)

    VALID = (
        snippet("""
            import numpy
            from OpenGLContext.render import shading
        """),
        snippet("""
            from . import OpenGL_helpers
            from .OpenGL import thing
        """),
        snippet("""
            import wgpu_helpers
            from openglcontext import OpenGL
        """),
    )
    INVALID = (
        Invalid(
            snippet("""
                from OpenGL import GL
                import OpenGL.GL.shaders
                import wgpu
            """),
            (1, 2, 3),
        ),
        Invalid(
            snippet("""
                from OpenGL.GL import *

                def upload():
                    from OpenGL.GLES3 import glFinish
                    glFinish()
            """),
            (1, 4),
        ),
        Invalid(
            snippet("""
                import typing, numpy

                if typing.TYPE_CHECKING:
                    import wgpu.backends
                import os, OpenGL
            """),
            (4, 5),
        ),
        Invalid(
            snippet("""
                import importlib

                gl = importlib.import_module('OpenGL.GL')
                native = __import__('wgpu')
            """),
            (3, 4),
        ),
    )

    def visit(self, node: ast.AST, module: Module) -> Iterator[Finding]:  # noqa: ARG002 the rule reads the node alone
        if isinstance(node, ast.ImportFrom):
            names = [] if node.level else [node.module or '']
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        else:
            assert isinstance(node, ast.Call)
            names = _imported_by_call(node)
        apis = [name for name in names if name.split('.')[0] in API_PACKAGES]
        if apis:
            yield self.finding(
                node,
                "import of %s outside a backend: call it through the library's own "
                'interface and put the call in the backend module that implements it'
                % (', '.join(apis),),
            )


def _imported_by_call(node: ast.Call) -> list[str]:
    """The module a call to ``__import__`` or ``import_module`` names as a literal, as a list."""
    function = node.func
    name = function.attr if isinstance(function, ast.Attribute) else getattr(function, 'id', '')
    if name not in ('__import__', 'import_module'):
        return []
    argument: ast.expr | None = node.args[0] if node.args else None
    for keyword in node.keywords:
        if keyword.arg == 'name':
            argument = keyword.value
    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
        return [argument.value]
    return []
