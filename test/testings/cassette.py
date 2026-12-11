"""
Record and replay of the HTTP traffic of the tests, based on ``vcrpy``.

Every test owns one cassette, ``test/cassettes/<module path>/<Class>.<test>.yaml``. The modes
(``pytest --nyaa-record=<mode>`` or the environment variable ``PYNYAASI_VCR_MODE``) are:

====== ==============================================================================================
mode   behaviour
====== ==============================================================================================
none   (default) replay only. A request which is not in the cassette fails the test, and a test
       without a cassette cannot reach the network. This is what CI runs.
new    replay what exists and record what is missing.
rewrite delete and record again the cassette of every test that runs.
live   no cassette at all, the tests talk to the real sites (drift detection).
====== ==============================================================================================
"""
import os
import re
from typing import Optional

import vcr

MODES = ('none', 'new', 'rewrite', 'live')
MODE_ENV = 'PYNYAASI_VCR_MODE'
DEFAULT_MODE = 'none'

CASSETTE_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', 'cassettes'))

# response headers that carry no information for the tests, but change on every request
_DROPPED_HEADERS = {
    'set-cookie', 'cookie', 'authorization', 'date', 'report-to', 'nel', 'alt-svc', 'server-timing',
    'expect-ct', 'cf-ray', 'cf-cache-status', 'cf-request-id', 'etag', 'last-modified', 'age',
}


def resolve_mode(option: Optional[str] = None) -> str:
    """Mode from the command line option first, then the environment, then the default."""
    mode = (option or os.environ.get(MODE_ENV) or DEFAULT_MODE).strip().lower()
    if mode not in MODES:
        raise ValueError(f'Unknown record mode {mode!r}, one of {", ".join(MODES)} expected.')
    return mode


def cassette_path(nodeid: str) -> str:
    """``test/nyaasi/test_client.py::TestX::test_y[a/b]`` -> ``<CASSETTE_DIR>/nyaasi/test_client/TestX.test_y[a_b].yaml``"""
    file_part, *names = nodeid.split('::')
    file_part = re.sub(r'\.py$', '', file_part)
    segments = [seg for seg in re.split(r'[\\/]', file_part) if seg]
    if segments and segments[0] == 'test':
        segments = segments[1:]
    name = re.sub(r'[^\w.\[\]-]+', '_', '.'.join(names)) or 'module'
    return os.path.join(CASSETTE_DIR, *segments, f'{name}.yaml')


def _scrub_response(response):
    headers = response.get('headers', {})
    for key in list(headers):
        if key.lower() in _DROPPED_HEADERS or key.lower().startswith('cf-'):
            del headers[key]
    return response


def make_vcr(mode: str) -> vcr.VCR:
    assert mode in ('none', 'new', 'rewrite'), mode
    return vcr.VCR(
        # ``rewrite`` removes the file before the test, so ``once`` records everything again
        record_mode={'none': 'none', 'new': 'new_episodes', 'rewrite': 'once'}[mode],
        match_on=('method', 'scheme', 'host', 'port', 'path', 'query'),
        filter_headers=('Cookie', 'Authorization', 'User-Agent'),
        before_record_response=_scrub_response,
        decode_compressed_response=True,
        # the scripted servers of the tests run on 127.0.0.1, they are not traffic of the sites
        ignore_localhost=True,
    )
