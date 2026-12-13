"""Run the tutorial entry points against small, disposable reStructuredText pages."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def pages(tmp_path):
    examples = tmp_path / 'docs' / 'source' / 'sample pages'
    examples.mkdir(parents=True)
    for filename in ('pytest.ini', 'Makefile', 'docs/source/conftest.py'):
        shutil.copyfile(ROOT / filename, tmp_path / filename)
    return examples


def run_pages(directory, *command):
    # Share one source tree. Older pytest-cov versions count every copied package separately.
    return subprocess.run(
        command, cwd=directory.parents[2],
        env={**os.environ, 'PYTHONPATH': str(ROOT), 'PYTHONUTF8': '1'},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
    )


@pytest.mark.unittest
def test_console_pytest_runs_the_network_tutorial_without_pythonpath(tmp_path):
    # Use the real checkout so a missing project import path cannot hide behind a fixture.
    env = {**os.environ, 'PYTHONUTF8': '1'}
    env.pop('PYTHONPATH', None)
    result = subprocess.run(
        ['pytest', 'docs/source/tutorials/network/index.rst', '-q', '-o', f'cache_dir={tmp_path}'],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
    )
    assert result.returncode == 0, result.stdout
    assert 'passed' in result.stdout


@pytest.mark.unittest
def test_scope_and_filter_run_only_explicit_examples(pages):
    (pages / 'other.rst').write_text('.. doctest::\n\n    >>> 1\n    2\n', encoding='utf-8')
    page = pages / 'selected.rst'
    page.write_text('''
.. code-block:: python

    raise RuntimeError("display only")

>>> 1
2

.. doctest::

    >>> from pathlib import Path
    >>> Path("marker").touch()
    >>> count = 3
    >>> count * 2
    6

.. testcode::

    from pathlib import Path
    print(Path("marker").exists(), "count" in globals())

.. testoutput::

    False False
''', encoding='utf-8')
    for scope, options in [(pages, '-k selected -x'), (page, '-q')]:
        result = run_pages(pages, 'make', 'docs_doctest', f'DOCS_DOCTEST_SCOPE={scope.as_posix()}',
                           f'DOCS_DOCTEST_ARGS={options}')
        assert result.returncode == 0, result.stdout
        assert '2 passed' in result.stdout
    assert not list(pages.parents[2].rglob('marker'))


@pytest.mark.unittest
def test_last_failed_reruns_the_whole_block(pages):
    page = pages / 'guide.rst'
    source = '''
.. doctest::

    >>> 1 + 1
    2

.. doctest::

    >>> from pynyaasi.client import SizeProxy
    >>> SizeProxy("1.5 KiB").bytes
    1537
'''
    page.write_text(source, encoding='utf-8')
    command = (sys.executable, '-m', 'pytest', str(page), '-q')
    result = run_pages(pages, *command)
    assert result.returncode == 1, result.stdout
    assert '1536' in result.stdout and '1537' in result.stdout
    page.write_text(source.replace('1537', '1536'), encoding='utf-8')
    result = run_pages(pages, *command, '--lf')
    assert result.returncode == 0, result.stdout
    assert '1 passed' in result.stdout and '1 deselected' in result.stdout


@pytest.mark.unittest
def test_tutorial_isolation_does_not_affect_other_pytest_targets(pages):
    page = pages / 'guide.rst'
    page.write_text('.. doctest::\n\n    >>> 2 + 2\n    4\n', encoding='utf-8')
    ordinary = pages.parents[2] / 'test_address.py'
    ordinary.write_text('''
import socket

def test_loopback():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
''', encoding='utf-8')
    text = pages.parents[2] / 'test_shell.txt'
    text.write_text('>>> 1 + 2\n3\n', encoding='utf-8')
    result = run_pages(pages, sys.executable, '-m', 'pytest', str(page), str(ordinary), str(text), '-q')
    assert result.returncode == 0, result.stdout
    assert '3 passed' in result.stdout


@pytest.mark.unittest
@pytest.mark.parametrize(('source', 'diagnostic'), [
    ('.. doctest::\n\n    >>> 1  # doctest: +SKIP\n    2', 'SKIP'),
    ('.. doctest::\n    :options: +SKIP\n\n    >>> 1\n    2', 'SKIP'),
    ('.. doctest::\n\n    >>> import socket\n    >>> socket.getaddrinfo("127.0.0.1", 80)', 'Network access'),
    ('.. doctest::\n\n    >>> True\n    1', 'True'),
    ('.. doctest::\n\n    # missing prompt', 'empty'),
    ('.. testcode::\n\n    print(1)\n\n.. testoutput::\n\n    2', 'Expected'),
    ('.. testcode::\n\n    print(1)', 'testoutput'),
    ('.. testoutput::\n\n    1', 'testcode'),
    ('.. testcode::\n\n    print(1)\n\n.. testcode::\n\n    print(2)', 'testoutput'),
    ('.. code-block:: python\n\n    raise RuntimeError()', 'no tests ran'),
], ids=['skip', 'options', 'dns', 'boolean', 'empty', 'wrong-output', 'missing-output',
        'orphan-output', 'duplicate-script', 'display-only'])
def test_broken_tutorial_fails(pages, source, diagnostic):
    (pages / 'guide.rst').write_text(source + '\n', encoding='utf-8')
    result = run_pages(pages, sys.executable, '-m', 'pytest', str(pages), '-q')
    assert result.returncode != 0, result.stdout
    assert diagnostic in result.stdout, result.stdout
