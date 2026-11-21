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
    shaders`, and the same forms for `wgpu`, at module level, in a function or
    under `if TYPE_CHECKING:`. A relative import is never one. Each statement
    is reported once.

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
    nodes = (ast.Import, ast.ImportFrom)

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
    )

    def visit(self, node: ast.AST, module: Module) -> Iterator[Finding]:  # noqa: ARG002 the rule reads the node alone
        if isinstance(node, ast.ImportFrom):
            if node.level:
                return
            names = [node.module or '']
        else:
            assert isinstance(node, ast.Import)
            names = [alias.name for alias in node.names]
        for name in names:
            package = name.split('.')[0]
            if package in API_PACKAGES:
                yield self.finding(
                    node,
                    "import of %s outside a backend: call it through the library's own "
                    'interface and put the call in the backend module that implements it' % (name,),
                )
                return
