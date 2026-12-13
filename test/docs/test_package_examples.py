"""Exercise the same offline doctest entry point used in Code Test."""

import os
import subprocess
from pathlib import Path

import pytest


def run_examples(path, *options):
    return subprocess.run(
        ['make', 'doctest', f'DOCTEST_SCOPE={path.as_posix()}', *options],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, 'PYTHONUTF8': '1'},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
    )


@pytest.mark.unittest
def test_example_groups_are_independent(tmp_path):
    # An external example may live below another project's discovery hooks and configuration.
    (tmp_path / 'conftest.py').write_text('raise RuntimeError("unrelated parent project")\n', encoding='utf-8')
    scope = tmp_path / 'external examples'
    scope.mkdir()
    (scope / 'pytest.ini').write_text('[pytest]\naddopts = --collect-only\n', encoding='utf-8')
    path = scope / 'guide.py'
    path.write_text('''
"""
>>> from pathlib import Path
>>> from pynyaasi.utils import configure_http_backend
>>> configure_http_backend(lambda: None)
>>> marker = Path('marker')
>>> marker.touch()
>>> marker.exists()
True
"""

def another_example():
    """
    >>> from pathlib import Path
    >>> from pynyaasi.utils import get_session
    >>> Path('marker').exists()
    False
    >>> get_session() is not None
    True
    """
''', encoding='utf-8')
    result = run_examples(path)
    assert result.returncode == 0, result.stdout
    assert '2 groups, 10 examples' in result.stdout
    assert '4 passed' in result.stdout


@pytest.mark.unittest
def test_package_selection_runs_both_copies_of_the_requested_example(tmp_path):
    path = tmp_path / 'examples.py'
    path.write_text('''
def selected():
    """
    >>> 2 + 3
    5
    """

def other():
    """
    >>> 1
    2
    """
''', encoding='utf-8')
    result = run_examples(path, 'DOCTEST_ARGS=-k selected -x')
    assert result.returncode == 0, result.stdout
    assert '2 passed' in result.stdout
    assert '2 deselected' in result.stdout
    assert 'collected 4 items' in result.stdout
    result = run_examples(path, 'DOCTEST_ARGS=-k "selected and independent"')
    assert result.returncode == 0, result.stdout
    assert '1 passed' in result.stdout and '3 deselected' in result.stdout
    assert 'Independent: 1 group, 1 example' in result.stdout


@pytest.mark.unittest
def test_last_failed_keeps_the_independent_failure_until_the_example_is_self_contained(tmp_path):
    path = tmp_path / 'retry.py'
    source = '''
answer = 42

def calculation():
    """
    >>> answer
    430
    """

def other():
    """
    >>> 1 + 1
    2
    """
'''
    cache = tmp_path / 'cache'
    options = f'DOCTEST_ARGS=-o "cache_dir={cache.as_posix()}"'
    path.write_text(source, encoding='utf-8')
    result = run_examples(path, options + ' -k calculation')
    assert result.returncode != 0, result.stdout
    assert '2 failed' in result.stdout, result.stdout

    # Correcting the answer still leaves an implicit dependency on the module.
    # Change the file length too, so the bytecode cache cannot reuse a same-second edit.
    corrected = source.replace('430', '42')
    path.write_text(corrected, encoding='utf-8')
    result = run_examples(path, options + ' --lf')
    assert result.returncode != 0, result.stdout
    assert 'NameError' in result.stdout and '1 failed, 1 passed' in result.stdout, result.stdout

    fixed = corrected.replace('>>> answer', '>>> answer = 42\n    >>> answer')
    path.write_text(fixed, encoding='utf-8')
    result = run_examples(path, options + ' --lf')
    assert result.returncode == 0, result.stdout
    assert '1 passed, 3 deselected' in result.stdout, result.stdout
    # With no failures left in this project's cache, --lf runs all examples again.
    result = run_examples(path, options + ' --lf')
    assert result.returncode == 0, result.stdout
    assert '4 passed' in result.stdout, result.stdout


@pytest.mark.unittest
@pytest.mark.parametrize(('source', 'diagnostic'), [
    ('"""\n>>> 6 * 7\n43\n"""', 'Expected:'),
    ('"""\n>>> answer\n42\n"""\nanswer = 42', 'NameError'),
    ('"""\n>>> 1\n1\n>>> 2  # doctest: +SKIP\n3\n"""', 'SKIP'),
    ('"""\n>>> import socket\n>>> socket.getaddrinfo("127.0.0.1", 80)\n"""', 'Network access'),
    ('"""\n>>> import socket\n>>> socket.socket().close()\n"""', 'Network access'),
    ('"""\n>>> import socket\n>>> _ = socket.getnameinfo(("127.0.0.1", 80), socket.NI_NUMERICHOST)\n"""', 'Network access'),
    ('"""\n>>> import pytest\n>>> pytest.skip("later")\n"""', 'skip'),
    ('"""\n>>> callable(getfixture)\nTrue\n"""', 'NameError'),
    ('def test_empty(): pass', 'is not a doctest'),
    ('"""No examples."""', 'no tests ran'),
    (None, 'not found'),
], ids=['output', 'implicit-name', 'partial-skip', 'dns', 'socket', 'reverse', 'runtime-skip',
        'fixture', 'unit-only', 'empty', 'missing'])
def test_unusable_examples_fail(tmp_path, source, diagnostic):
    path = tmp_path / 'test_sample.py'
    if source is not None:
        path.write_text(source, encoding='utf-8')
    result = run_examples(path)
    assert result.returncode != 0, result.stdout
    assert diagnostic in result.stdout, result.stdout
