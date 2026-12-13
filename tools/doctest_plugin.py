"""Run package doctests offline, both in their module and as independent examples."""

import doctest
import sys
from copy import copy

import pytest

from pynyaasi.utils import configure_http_backend

# Pytest treats a bracketed suffix as a parameter ID when looking up --lf entries.
INDEPENDENT_SUFFIX = '-independent'


def block_network(event, args):
    """Reject sockets and DNS lookups before a copied example can contact a site."""
    if event in {'socket.__new__', 'socket.getaddrinfo', 'socket.getnameinfo',
                 'socket.gethostbyname', 'socket.gethostbyaddr'}:
        raise RuntimeError('Network access is disabled in documentation examples')


# CPython otherwise hides audit hooks from debuggers and branch coverage.
block_network.__cantrace__ = True


def pytest_sessionstart(session):
    """This plugin runs only in the dedicated doctest process, including collection."""
    sys.addaudithook(block_network)


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report():
    """Report both copies to pytest before it counts, selects or reorders items."""
    report = (yield).get_result()
    for item in list(report.result):
        if hasattr(item, 'dtest'):
            report.result.append(type(item).from_parent(
                item.parent, name=item.name + INDEPENDENT_SUFFIX, runner=item.runner, dtest=copy(item.dtest),
            ))


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """Fail invalid examples even if pytest would later deselect them."""
    for item in items:
        if not hasattr(item, 'dtest'):
            raise pytest.UsageError(f'{item.nodeid} is not a doctest')
        test = item.dtest
        for example in test.examples:
            if example.options.get(doctest.SKIP):
                line = test.lineno + example.lineno + 1
                raise pytest.UsageError(f'{test.filename}:{line} {test.name} uses +SKIP')


def pytest_report_collectionfinish(items):
    """Report distinct group and statement counts for each pass."""
    counts = []
    for label, independent in [('Module', False), ('Independent', True)]:
        selected = [item for item in items if item.name.endswith(INDEPENDENT_SUFFIX) == independent]
        examples = sum(len(item.dtest.examples) for item in selected)
        counts.append(f'{label}: {len(selected)} group{"s" if len(selected) != 1 else ""}, '
                      f'{examples} example{"s" if examples != 1 else ""}')
    return ' / '.join(counts)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_call(item):
    """Discard even pytest's fixture helpers after it fills in the namespace."""
    if item.name.endswith(INDEPENDENT_SUFFIX):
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
