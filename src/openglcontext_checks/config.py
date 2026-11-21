"""`[tool.openglcontext-checks]`: which rules run on which files.

The project is the nearest directory at or above the starting one that holds
a `pyproject.toml`, and the table is read from that file; where it has no
table, every setting takes its default. A table in an enclosing project is not
used. The project's directory is the root: configured paths and globs are
relative to it, and the result cache lives in it.

Keys:

- `paths`: what a run with no arguments checks (default `["."]`).
- `select`: rule codes or code prefixes to run (default: every rule).
- `ignore`: codes or prefixes taken out of `select`.
- `exclude`: globs not checked, added to the dot-directories and the build and
  environment directories that are not. A path named on the command line or
  in `paths` is checked even where an exclusion matches it; exclusions apply
  to what is found beneath it.
- `per-file-ignores`: a table of glob to codes not run on the files it matches.
- `scopes`: a table of scope name to globs. A path is in a scope when it
  matches one of its globs and none of its globs written with a leading `!`.
  The `test` scope, which OGC221 to OGC223 run in, defaults to `tests/**`,
  `**/test_*.py`, `**/*_test.py` and `**/conftest.py`. The `script` scope,
  the programs run by path whose module level is their start-up and which
  OGC161 does not run on, is empty unless the project names its programs.
  The `loader` scope (the modules that read values and file names out of a
  document), the `pass` scope (the modules that draw) and the `boundary` scope
  (the modules OGC171 keeps from importing a graphics API) are empty unless
  the project names them.
- `sanctioned`: a table of rule code to the qualified names of the project's
  own API for what that rule reports, for the rules that point at one
  (OGC101, OGC102, OGC111, OGC121, OGC151). They replace the rule's default,
  which names OpenGLContext's API; a rule's docstring says what it does with
  them.
- `checked-types`: the qualified names of the project's own checked types,
  which the mypy plugin (`openglcontext_checks.mypy_plugin`) refuses to see
  made or subclassed outside the module defining them. Added to
  OpenGLContext's own, which are refused everywhere.
- `contained-paths`: the qualified names of the checked types that are paths
  a module in the `loader` scope may open. Added to OpenGLContext's
  `ContainedPath`.

An unknown key, an unknown code or scope, or a value of the wrong type is a
`ConfigError`.
"""

from __future__ import annotations

import dataclasses
import os
import sys
from collections.abc import Iterable, Mapping, Sequence

from .globs import matches
from .rules import ALL_RULES, RULES

# tomli stands in for tomllib on Python 3.10. Each interpreter runs one of the
# two imports, so both are left out of the coverage count.
if sys.version_info >= (3, 11):  # pragma: no cover - Python 3.11 and later
    import tomllib
else:  # pragma: no cover - Python 3.10
    import tomli as tomllib

TABLE = 'openglcontext-checks'

#: Never checked, in any project, unless named: every file or directory whose
#: name starts with a dot (version control, tool caches, virtualenvs, agents'
#: worktrees), and the usual environment and build directories.
DEFAULT_EXCLUDE = (
    '.*',
    'venv',
    '*.egg-info',
    '__pycache__',
    '_build',
    'build',
    'dist',
    'node_modules',
    'site-packages',
)

#: The globs each scope has where the configuration does not name its own.
DEFAULT_SCOPES: Mapping[str, tuple[str, ...]] = {
    'test': ('tests/**', '**/test_*.py', '**/*_test.py', '**/conftest.py'),
    'script': (),
    'loader': (),
    'pass': (),
    'boundary': (),
}

#: Every scope some rule runs in, or does not run in.
KNOWN_SCOPES = frozenset(
    scope for rule in ALL_RULES for scope in (rule.scope, rule.exempt_scope) if scope
)

_KEYS = frozenset(
    {
        'paths',
        'select',
        'ignore',
        'exclude',
        'per-file-ignores',
        'scopes',
        'sanctioned',
        'checked-types',
        'contained-paths',
    }
)


class ConfigError(Exception):
    """A configuration, or a command line, that cannot be run as written."""


@dataclasses.dataclass(frozen=True)
class Config:
    """The effective settings for one project."""

    #: The project root, absolute.
    root: str
    #: The pyproject.toml the settings came from, or None.
    source: str | None = None
    paths: tuple[str, ...] = ('.',)
    select: frozenset[str] = frozenset(RULES)
    ignore: frozenset[str] = frozenset()
    exclude: tuple[str, ...] = ()
    per_file_ignores: tuple[tuple[str, frozenset[str]], ...] = ()
    scopes: tuple[tuple[str, tuple[str, ...]], ...] = tuple(DEFAULT_SCOPES.items())
    #: Rule code to the project's own sanctioned names, for the rules it names.
    sanctioned: tuple[tuple[str, tuple[str, ...]], ...] = ()
    #: The project's own checked types, for the mypy plugin.
    checked_types: tuple[str, ...] = ()
    #: The project's own checked path types, for the mypy plugin.
    contained_paths: tuple[str, ...] = ()

    @property
    def selected(self) -> tuple[str, ...]:
        """The codes that run, before any per-file ignore, in order."""
        return tuple(sorted(self.select - self.ignore))

    def codes_for(self, path: str) -> frozenset[str]:
        """The codes that run on the project-relative `path`."""
        codes = self.select - self.ignore
        for pattern, ignored in self.per_file_ignores:
            if matches(pattern, path):
                codes -= ignored
        return codes

    def scopes_for(self, path: str) -> frozenset[str]:
        """The scopes the project-relative `path` is in."""
        return frozenset(name for name, patterns in self.scopes if _in_scope(patterns, path))

    def is_excluded(self, path: str, named: str = '') -> bool:
        """Whether the project-relative `path` is left out.

        `named` is the path the caller named that `path` was found under (or
        is): a pattern that matches it matched because it was named, and does
        not exclude anything beneath it.
        """
        named = '' if named == '.' else named
        return any(
            matches(pattern, path) and not (named and matches(pattern, named))
            for pattern in (*DEFAULT_EXCLUDE, *self.exclude)
        )

    def covers(self, path: str) -> bool:
        """Whether a run with no arguments reaches the project-relative `path`.

        It must be inside one of the configured `paths` and matched by no
        exclusion. A path outside the project root is not covered.
        """
        if path == '..' or path.startswith('../'):
            return False
        inside = any(
            base in ('.', '') or path == base or path.startswith(base + '/')
            for base in (configured.removeprefix('./').rstrip('/') for configured in self.paths)
        )
        return inside and not self.is_excluded(path)

    def settings_for(self, path: str) -> str:
        """Everything in the configuration that decides `path`'s findings, as text."""
        return '%s|%s|%s' % (
            ','.join(sorted(self.codes_for(path))),
            ','.join(sorted(self.scopes_for(path))),
            ';'.join('%s=%s' % (code, ','.join(names)) for code, names in self.sanctioned),
        )

    def with_overrides(self, *, select: Sequence[str] | None, ignore: Sequence[str]) -> Config:
        """These settings with a command line's codes: `select` replaces, `ignore` adds."""
        chosen = self.select if select is None else _expand(select, '--select')
        return dataclasses.replace(
            self, select=chosen, ignore=self.ignore | _expand(ignore, '--ignore')
        )


def load_config(start: str) -> Config:
    """The configuration for the project containing the directory `start`.

    The project is the nearest directory at or above `start` holding a
    `pyproject.toml`. Its table, or the defaults when it has none, is the
    configuration; a table further up belongs to an enclosing project, whose
    paths and globs are relative to another root.
    """
    start = os.path.abspath(start)
    for directory in _parents(start):
        candidate = os.path.join(directory, 'pyproject.toml')
        if not os.path.isfile(candidate):
            continue
        tool = _read(candidate).get('tool')
        table = tool.get(TABLE) if isinstance(tool, dict) else None
        if table is not None:
            return _from_table(table, directory, candidate)
        return Config(root=directory, source=candidate)
    return Config(root=start)


def _in_scope(patterns: Sequence[str], path: str) -> bool:
    """Whether `path` matches a glob of `patterns` and none of its `!` globs."""
    wanted = [pattern for pattern in patterns if not pattern.startswith('!')]
    unwanted = [pattern[1:] for pattern in patterns if pattern.startswith('!')]
    return any(matches(pattern, path) for pattern in wanted) and not any(
        matches(pattern, path) for pattern in unwanted
    )


def _parents(start: str) -> list[str]:
    """`start` and each directory above it."""
    found = [start]
    while os.path.dirname(found[-1]) != found[-1]:
        found.append(os.path.dirname(found[-1]))
    return found


def _read(path: str) -> dict[str, object]:
    try:
        with open(path, 'rb') as handle:
            data: dict[str, object] = tomllib.load(handle)
            return data
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigError('%s: cannot read: %s' % (path, error)) from error


def _from_table(table: object, root: str, source: str) -> Config:
    where = '%s [tool.%s]' % (source, TABLE)
    if not isinstance(table, dict):
        raise ConfigError('%s must be a table' % (where,))
    unknown = sorted(set(table) - _KEYS)
    if unknown:
        raise ConfigError('%s: unknown key %r' % (where, unknown[0]))
    try:
        paths = tuple(_strings(table.get('paths', ['.']), 'paths'))
        if not paths:
            raise ConfigError('paths must name at least one path')
        select = _expand(_strings(table.get('select', sorted(RULES)), 'select'), 'select')
        ignore = _expand(_strings(table.get('ignore', []), 'ignore'), 'ignore')
        exclude = tuple(_strings(table.get('exclude', []), 'exclude'))
        per_file = tuple(
            (pattern, _expand(_strings(codes, 'per-file-ignores.' + pattern), 'per-file-ignores'))
            for pattern, codes in _table(table.get('per-file-ignores', {}), 'per-file-ignores')
        )
        scopes = dict(DEFAULT_SCOPES)
        for name, patterns in _table(table.get('scopes', {}), 'scopes'):
            if name not in KNOWN_SCOPES:
                raise ConfigError(
                    'scopes: unknown scope %r (known: %s)' % (name, ', '.join(sorted(KNOWN_SCOPES)))
                )
            scopes[name] = tuple(_strings(patterns, 'scopes.' + name))
        sanctioned = tuple(
            (code, _sanctioned(code, names))
            for code, names in sorted(_table(table.get('sanctioned', {}), 'sanctioned'))
        )
        checked_types = _class_names(table.get('checked-types', []), 'checked-types')
        contained_paths = _class_names(table.get('contained-paths', []), 'contained-paths')
    except ConfigError as error:
        raise ConfigError('%s: %s' % (where, error)) from None
    return Config(
        root=root,
        source=source,
        paths=paths,
        select=select,
        ignore=ignore,
        exclude=exclude,
        per_file_ignores=per_file,
        scopes=tuple(scopes.items()),
        sanctioned=sanctioned,
        checked_types=checked_types,
        contained_paths=contained_paths,
    )


def _sanctioned(code: str, names: object) -> tuple[str, ...]:
    """The qualified names a project gives rule `code` as its sanctioned API."""
    if code not in RULES:
        raise ConfigError('sanctioned: unknown rule code %r' % (code,))
    if RULES[code].sanctioned is None:
        raise ConfigError('sanctioned: %s points at no sanctioned API' % (code,))
    where = 'sanctioned.' + code
    chosen = _strings(names, where)
    if not chosen:
        raise ConfigError('%s must name at least one qualified name' % (where,))
    for name in chosen:
        if not all(part.isidentifier() for part in name.split('.')):
            raise ConfigError('%s: %r is not a dotted name' % (where, name))
    return tuple(chosen)


def _class_names(value: object, where: str) -> tuple[str, ...]:
    """The qualified class names `value` lists: a module and a class at least."""
    names = _strings(value, where)
    for name in names:
        parts = name.split('.')
        if len(parts) < 2 or not all(part.isidentifier() for part in parts):
            raise ConfigError('%s: %r is not a dotted name' % (where, name))
    return tuple(names)


def _strings(value: object, name: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError('%s must be a list of strings' % (name,))
    return value


def _table(value: object, name: str) -> Iterable[tuple[str, object]]:
    if not isinstance(value, dict):
        raise ConfigError('%s must be a table' % (name,))
    return value.items()


def _expand(selectors: Iterable[str], name: str) -> frozenset[str]:
    """The rule codes `selectors` name: each a code or a prefix of at least one."""
    codes: set[str] = set()
    for selector in selectors:
        chosen = {
            code for code in RULES if selector.startswith('OGC') and code.startswith(selector)
        }
        if not chosen:
            raise ConfigError('%s: unknown rule code %r' % (name, selector))
        codes |= chosen
    return frozenset(codes)
