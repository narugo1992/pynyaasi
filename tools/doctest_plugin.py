"""Run package doctests offline, both in their module and as independent examples."""

import doctest
import sys
from copy import copy

import pytest

from pynyaasi.utils import configure_http_backend


def _block_network(event, args):
    """Reject sockets and DNS lookups before a copied example can contact a site."""
    if event in {'socket.__new__', 'socket.getaddrinfo', 'socket.getnameinfo',
                 'socket.gethostbyname', 'socket.gethostbyaddr'}:
        raise RuntimeError('Network access is disabled in package examples')


# CPython otherwise hides audit hooks from debuggers and branch coverage.
_block_network.__cantrace__ = True


def pytest_sessionstart(session):
    """This plugin runs only in the dedicated doctest process, including collection."""
    sys.addaudithook(_block_network)


def pytest_collection_modifyitems(items):
    """Give each collected group a second run without the defining module's globals."""
    for item in list(items):
        if not hasattr(item, 'dtest'):
            raise pytest.UsageError(f'{item.nodeid} is not a doctest')
        test = item.dtest
        for example in test.examples:
            if example.options.get(doctest.SKIP):
                line = test.lineno + example.lineno + 1
                raise pytest.UsageError(f'{test.filename}:{line} {test.name} uses +SKIP')
        items.append(type(item).from_parent(
            item.parent, name=f'{item.name}[independent]', runner=item.runner, dtest=copy(test),
        ))


def pytest_report_collectionfinish(items):
    """Report distinct group and statement counts for each pass."""
    groups = len(items) // 2
    examples = sum(len(item.dtest.examples) for item in items[:groups])
    return f'Module and independent runs, each with {groups} groups, {examples} examples'


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_call(item):
    """Discard even pytest's fixture helpers after it fills in the namespace."""
    if item.name.endswith('[independent]'):
        item.dtest.globs = {'__name__': '__main__'}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport():
    """Reject dynamic skips before pytest counts the failures for its exit code."""
    outcome = yield
    report = outcome.get_result()
    if report.skipped:
        report.outcome = 'failed'
        report.longrepr = f'{report.nodeid} skipped an example'


@pytest.fixture(autouse=True)
def isolate_example(tmp_path, monkeypatch):
    """Keep files and session configuration local to the current group, even on failure."""
    monkeypatch.chdir(tmp_path)
    try:
        yield
    finally:
        configure_http_backend()
