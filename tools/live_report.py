"""Write only source locations and fixed diagnostic fields from the live pytest run.

The Make target keeps pytest's terminal output private. Tracebacks, assertion
diffs, warning text and parameter IDs can all contain query or response data.
"""

import os
import re
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from pynyaasi.client import NyaaFormatWarning, NyaaParseError
from pynyaasi.nyaasi import NYAASI_ENDPOINT
from pynyaasi.sukebei import SUKEBEI_ENDPOINT
from test.testings.observations import SiteMismatch

_SITES = {NYAASI_ENDPOINT: 'nyaa.si', SUKEBEI_ENDPOINT: 'sukebei.nyaa.si'}
_FIELDS = {'category', 'comments', 'seeders', 'leechers', 'downloads', 'information'}


def _write(*parts):
    with open(os.environ['PYNYAASI_LIVE_REPORT'], 'a', encoding='utf-8') as output:
        print(*parts, file=output)


def _failure(item, error):
    """Read structured context only. A server can supply even the name of a new field."""
    site = getattr(item.funcargs.get('client_class'), '__endpoint__', None)
    fallback = {'nyaasi': 'nyaa.si', 'sukebei': 'sukebei.nyaa.si'}.get(item.path.parent.name, 'test')
    operation = 'check'
    page = resource = None
    reason = [type(error).__name__]
    if isinstance(error, SiteMismatch):
        source = error.location
        site, operation, page, resource = source.site, source.operation, source.page, source.resource_id
        reason.append(error.invariant)
    elif isinstance(error, (NyaaFormatWarning, NyaaParseError)):
        site, operation, page, resource = error.site, error.operation, error.page, error.resource_id
        if isinstance(error, NyaaFormatWarning):
            reason.append(error.field if error.field in _FIELDS else 'unknown label')
    else:
        # Use a failed request in preference to the last successful page of a multi-page test.
        responses = item.funcargs.get('site_responses')
        request = getattr(error, 'request', None)
        if request is None and responses:
            request = responses[-1]
        url = getattr(request, 'url', '') or ''
        for endpoint in _SITES:
            if url.startswith(endpoint + '/'):
                site = endpoint
                target = urlsplit(url)
                detail = re.fullmatch(r'/view/([0-9]+)', target.path)
                if detail:
                    operation, resource = 'get_resource', detail[1]
                else:
                    operation, page = 'search', parse_qs(target.query).get('p', [None])[0]
        if isinstance(error, requests.RequestException) and error.response is not None:
            reason.append(f'status={error.response.status_code}')

    context = [_SITES.get(site, fallback), operation if operation in ('search', 'get_resource') else 'check']
    for key, value in [('page', page), ('resource', resource)]:
        if re.fullmatch('[0-9]+', str(value)):
            context.append(f'{key}={value}')
    return context + reason


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Name a failed check by its function, never by its parameterised node ID."""
    report = (yield).get_result()
    if report.failed:
        name = item.name.partition('[')[0]
        _write('FAIL', name, *_failure(item, getattr(call.excinfo, 'value', None)))


def pytest_terminal_summary(terminalreporter, exitstatus):
    """Emit a completion record only when pytest actually executed tests."""
    stats = terminalreporter.stats
    passed = len(stats.get('passed', []))
    failed = len(stats.get('failed', []))
    errors = len(stats.get('error', []))
    if passed or failed or errors:
        _write(f'Live tests (pytest exit={int(exitstatus)})', passed, 'passed,', failed, 'failed,', errors, 'errors')
