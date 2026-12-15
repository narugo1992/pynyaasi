"""Compare documentation with the definitions a reader can import from pynyaasi."""

import ast
import re
from collections import Counter
from pathlib import Path

import pytest


PACKAGE = Path(__file__).resolve().parents[2] / 'pynyaasi'
MODULES = sorted(PACKAGE.rglob('*.py'))
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def check_doc(node, location, example=False):
    doc = ast.get_docstring(node)
    assert doc, f'{location} missing docstring'
    prose = '\n'.join(line for line in doc.splitlines() if not line.lstrip().startswith(('>>>', '...')))
    # Allow inline literals, role targets and reST hyperlinks, including anonymous links.
    plain = re.sub(r'``[^`]*``|:(?:\w+:)?\w+:`[^`]+`|`[^`]+`__?', '', prose)
    assert '`' not in plain, f'{location} single backticks outside a role or link'
    if example:
        assert ('Example::' in doc and '>>>' in doc) or '.. code-block:: python' in doc, \
            f'{location} missing example'
    return doc


def check_fields(doc, location, expected, *tags):
    """Compare multisets so duplicate and obsolete fields fail alongside missing ones."""
    for tag in tags:
        actual = re.findall(rf'^[ \t]*:{tag} (\w+):[ \t]+\S', doc, re.MULTILINE)
        assert Counter(actual) == Counter(expected), f'{location} :{tag}: {actual}, expected {sorted(expected)}'


def check_function(node, location, owner=''):
    constructor = node.name == '__init__'
    prop = any(isinstance(d, ast.Name) and d.id == 'property' for d in node.decorator_list)
    doc = check_doc(node, location, example=not (prop or node.name.startswith('__')))
    args = node.args
    positional = args.posonlyargs + args.args
    names = [a.arg for a in positional + args.kwonlyargs + [args.vararg, args.kwarg]
             if a and a.arg not in ('self', 'cls')]
    if constructor:
        # Constructors can document the arguments on the class or on __init__.
        assert not (re.search(r':(?:param|type) ', owner) and re.search(r':(?:param|type) ', doc)), \
            f'{location} split constructor parameters'
        doc = owner + '\n' + doc
    else:
        for tag in ('return', 'rtype'):
            assert len(re.findall(rf'^[ \t]*:{tag}:[ \t]+\S', doc, re.MULTILINE)) == 1, \
                f'{location} expected one :{tag}:'
    check_fields(doc, location, names, 'param', 'type')
    defaults = positional[len(positional) - len(args.defaults):]
    defaults += [a for a, default in zip(args.kwonlyargs, args.kw_defaults) if default is not None]
    for arg in defaults:
        assert re.search(rf':type {arg.arg}:.*\boptional\b', doc), f'{location} mark {arg.arg} optional'


def check_class(node, location):
    doc = check_doc(node, location, example=True)
    fields = {a.target.id for a in node.body if isinstance(a, ast.AnnAssign)
              and isinstance(a.target, ast.Name) and not a.target.id.startswith('_')}
    has_constructor = False
    for method in node.body:
        if isinstance(method, FUNCTIONS) and (not method.name.startswith('_') or method.name.endswith('__')):
            check_function(method, f'{location}.{method.name} (line {method.lineno})', doc)
            if method.name == '__init__':
                has_constructor = True
                fields.update(a.attr for a in ast.walk(method)
                              if isinstance(a, ast.Attribute) and isinstance(a.ctx, ast.Store)
                              and isinstance(a.value, ast.Name) and a.value.id == 'self'
                              and not a.attr.startswith('_'))
    check_fields(doc, location, fields, 'ivar', 'vartype')
    # A dataclass may also spell out its generated constructor for readers.
    if not has_constructor and (':param ' in doc or ':type ' in doc):
        check_fields(doc, location, fields, 'param', 'type')


@pytest.mark.unittest
def test_api_members_are_unique():
    """Multiple overload signatures still describe one method in the generated API."""
    for page in (PACKAGE.parent / 'docs/source/api_doc').rglob('*.rst'):
        for members in re.findall(r'^ +:members: (.+)$', page.read_text(encoding='utf-8'), re.MULTILINE):
            names = [member.strip() for member in members.split(',')]
            assert len(names) == len(set(names)), (page, names)


@pytest.mark.unittest
@pytest.mark.parametrize('path', MODULES, ids=lambda path: path.relative_to(PACKAGE).as_posix())
def test_public_docstrings(path):
    module = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    check_doc(module, str(path))
    for node in module.body:
        if isinstance(node, (*FUNCTIONS, ast.ClassDef)) and not node.name.startswith('_'):
            location = f'{path}:{node.lineno} {node.name}'
            if isinstance(node, ast.ClassDef):
                check_class(node, location)
            else:
                check_function(node, location)
