"""OGC171, beyond its own examples."""

import pytest

from openglcontext_checks.config import load_config
from openglcontext_checks.engine import check_source


def _found(source, scopes=('boundary',)):
    return check_source(source, codes=['OGC171'], scopes=scopes)


def test_the_message_names_the_module_imported():
    (finding,) = _found('from OpenGL.GL import shaders\n')
    assert (finding.line, finding.column) == (1, 1)
    assert 'import of OpenGL.GL outside a backend' in finding.message


@pytest.mark.parametrize(
    'source',
    [
        'import OpenGL\n',
        'import OpenGL.GLES3 as ES\n',
        'from OpenGL import GL, GLU\n',
        'import wgpu\n',
        'from wgpu.backends import wgpu_native\n',
    ],
)
def test_each_form_of_import_is_reported_once(source):
    assert len(_found(source)) == 1


def test_a_statement_importing_two_apis_is_reported_once():
    assert len(_found('import OpenGL, wgpu\n')) == 1


def test_a_module_outside_the_boundary_scope_is_not_read():
    assert _found('from OpenGL import GL\n', scopes=()) == []


@pytest.mark.parametrize('source', ['from .OpenGL import GL\n', 'from .. import OpenGL\n'])
def test_a_relative_import_is_not_an_api(source):
    assert _found(source) == []


def test_a_package_that_only_starts_with_the_name_is_not_the_api():
    assert _found('import OpenGLContext\nfrom OpenGLContext.render import shading\n') == []


def test_a_reasoned_noqa_suppresses_it():
    assert _found('from OpenGL import GL  # noqa: OGC171 a bridge to the C extension\n') == []
    assert len(_found('from OpenGL import GL  # noqa: OGC171\n')) == 1


def test_the_boundary_scope_and_the_listed_modules_are_the_project_s(tmp_path):
    (tmp_path / 'pyproject.toml').write_text(
        '[tool.openglcontext-checks.scopes]\n'
        'boundary = ["lib/**"]\n'
        '[tool.openglcontext-checks.per-file-ignores]\n'
        '"lib/backends/**" = ["OGC171"]\n'
        '"lib/old.py" = ["OGC171"]\n'
    )
    config = load_config(str(tmp_path))
    assert 'boundary' in config.scopes_for('lib/new.py')
    assert 'boundary' not in config.scopes_for('app/main.py')
    assert 'OGC171' in config.codes_for('lib/new.py')
    assert 'OGC171' not in config.codes_for('lib/backends/gl/draw.py')
    assert 'OGC171' not in config.codes_for('lib/old.py')


def test_no_scope_is_configured_by_default(tmp_path):
    (tmp_path / 'pyproject.toml').write_text('')
    assert 'boundary' not in load_config(str(tmp_path)).scopes_for('lib/new.py')


@pytest.mark.parametrize(
    'source',
    [
        "import importlib\nimportlib.import_module('OpenGL.GL')\n",
        "import importlib as il\nil.import_module('wgpu')\n",
        "from importlib import import_module\nimport_module('OpenGL')\n",
        "__import__('wgpu')\n",
        "__import__('OpenGL.GLES3')\n",
        "import importlib\nimportlib.import_module(name='wgpu.backends')\n",
    ],
)
def test_an_import_by_a_literal_name_is_reported_once(source):
    assert len(_found(source)) == 1


def test_an_import_by_a_literal_name_is_reported_at_the_call():
    (finding,) = _found("import importlib\n\nloaded = importlib.import_module('OpenGL.GL')\n")
    assert (finding.line, finding.column) == (3, 10)
    assert 'import of OpenGL.GL outside a backend' in finding.message


@pytest.mark.parametrize(
    'source',
    [
        "import importlib\nimportlib.import_module('numpy')\n",
        "import importlib\nimportlib.import_module('OpenGLContext.render')\n",
        "__import__('os')\n",
        'import importlib\nimportlib.import_module(name)\n',
        "import importlib\nimportlib.import_module('.OpenGL', package='lib')\n",
        'import importlib\nimportlib.import_module()\n',
        'name.import_module()\n',
        'import_module = None\nimport_module(1)\n',
    ],
)
def test_an_import_by_another_name_is_not_an_api(source):
    assert _found(source) == []


def test_a_statement_importing_two_apis_names_both():
    (finding,) = _found('import numpy, OpenGL, wgpu.backends\n')
    assert 'import of OpenGL, wgpu.backends outside a backend' in finding.message


def test_a_statement_importing_one_api_names_only_that_one():
    (finding,) = _found('import numpy, OpenGL.GL\n')
    assert 'import of OpenGL.GL outside a backend' in finding.message
