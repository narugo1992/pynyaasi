"""Collect only explicit, offline tutorial examples from reStructuredText pages."""

import doctest
import io
import sys
from contextlib import redirect_stdout
from threading import Event

import pytest
from sybil import Region, Sybil
from sybil.parsers.rest.lexers import DirectiveLexer

from tools.doctest_plugin import block_network, isolate_example, pytest_runtest_makereport

FLAGS = doctest.ELLIPSIS | doctest.IGNORE_EXCEPTION_DETAIL | doctest.DONT_ACCEPT_TRUE_FOR_1


@pytest.fixture(scope='session')
def network_guard():
    """Install one audit hook, leaving unrelated tests free to use loopback sockets."""
    active = Event()

    def guard(event, args):
        if active.is_set():
            block_network(event, args)

    guard.__cantrace__ = True
    sys.addaudithook(guard)
    return active


@pytest.fixture()
def offline_tutorial(isolate_example, network_guard):
    """Restrict network access to the duration of this example, even on failure."""
    network_guard.set()
    try:
        yield
    finally:
        network_guard.clear()


def _run_prompts(example):
    """Keep setup and assertions in one pytest item, including on a --lf rerun."""
    source = example.parsed
    test = doctest.DocTestParser().get_doctest(
        source, {'__name__': '__main__'}, example.path, example.path, example.line + source.line_offset,
    )
    if not test.examples:
        pytest.fail('empty doctest directive')
    if any(statement.options.get(doctest.SKIP) for statement in test.examples):
        pytest.fail('Tutorial examples cannot use +SKIP')
    output = []
    doctest.DocTestRunner(verbose=False, optionflags=FLAGS).run(test, out=output.append)
    return ''.join(output)


def _run_script(example):
    """Compare stdout from the whole script with its paired testoutput block."""
    source, expected = example.parsed
    script = compile('\n' * (example.line + source.line_offset) + source, example.path, 'exec')
    with redirect_stdout(io.StringIO()) as output:
        exec(script, {'__name__': '__main__'})
    actual = output.getvalue()
    if not doctest.OutputChecker().check_output(expected.rstrip('\n') + '\n', actual, FLAGS):
        return f'Expected:\n{expected}\nGot:\n{actual}'


def _tutorial_blocks(document):
    """Require adjacent testcode and testoutput directives and reject silent skips."""
    pending = None
    for block in DirectiveLexer('doctest|testcode|testoutput')(document):
        fields = block.lexemes
        name = fields['directive']
        if fields['options'] or fields['arguments']:
            raise ValueError(f'{document.path} has unsupported {name} settings: {fields}')
        if pending is not None:
            if name != 'testoutput':
                raise ValueError(f'{document.path} needs testoutput after testcode')
            yield Region(pending.start, block.end, (pending.lexemes['source'], fields['source']), _run_script)
            pending = None
        elif name == 'doctest':
            yield Region(block.start, block.end, fields['source'], _run_prompts)
        elif name == 'testcode':
            pending = block
        else:
            raise ValueError(f'{document.path} has testoutput without testcode')
    if pending is not None:
        raise ValueError(f'{document.path} needs testoutput after testcode')


_collect_page = Sybil(
    parsers=[_tutorial_blocks], patterns=['*.rst'], fixtures=['offline_tutorial'],
).pytest()


@pytest.hookimpl(wrapper=True)
def pytest_collect_file(file_path, parent):
    """Replace pytest's whole-file doctest collector only for these RST pages."""
    collectors = yield
    page = _collect_page(file_path, parent)
    return [page] if page is not None else collectors
