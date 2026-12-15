"""Run the weekly entry point against controlled tests without contacting either site."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unittest
_ROOT = Path(__file__).resolve().parents[2]

_IMPORTS = """
import os
import warnings

import pytest
import requests

from pynyaasi.client import NyaaFormatWarning, NyaaParseError
from pynyaasi.nyaasi import NYAASI_ENDPOINT
from pynyaasi.sukebei import SUKEBEI_ENDPOINT
from test.testings.observations import check_listing

pytestmark = pytest.mark.unittest
"""


def _run(tmp_path, tests, options=''):
    scope = tmp_path / 'test' / 'nyaasi'
    scope.mkdir(parents=True)
    for name in ('Makefile', 'pytest.ini', 'test/conftest.py'):
        shutil.copy(_ROOT / name, tmp_path / name)
    (scope / 'test_control.py').write_text(_IMPORTS + tests, encoding='utf-8')
    return subprocess.run(
        ['make', 'live', 'RANGE_DIR=nyaasi', f'PYTEST_ARGS={options}'], cwd=tmp_path,
        env={**os.environ, 'PYTHONPATH': str(_ROOT), 'PYTHONUTF8': '1', 'PYTEST_ADDOPTS': '',
             'PYNYAASI_VCR_MODE': 'none'},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
    )


def test_explicit_warning_and_unrelated_warning(tmp_path):
    result = _run(tmp_path, """
def test_expected(nyaa_record_mode):
    assert nyaa_record_mode == 'live'
    with pytest.warns(NyaaFormatWarning):
        warnings.warn(NyaaFormatWarning(NYAASI_ENDPOINT, 'search', 'category', 'private', page=2))
    warnings.warn('private', UserWarning)
    os.write(2, b'private')
""")
    assert result.returncode == 0, result.stdout
    assert '1 passed' in result.stdout
    assert 'private' not in result.stdout


def test_unexpected_warning_alone_fails(tmp_path):
    result = _run(tmp_path, """
def test_change():
    warnings.warn(NyaaFormatWarning(SUKEBEI_ENDPOINT, 'search', 'seeders', 'private', page=2, resource_id=42))
""")
    assert result.returncode != 0, result.stdout
    assert 'sukebei.nyaa.si search page=2 resource=42 NyaaFormatWarning seeders' in result.stdout
    assert 'private' not in result.stdout


def test_live_failure_report(tmp_path):
    result = _run(tmp_path, """
def test_source():
    check_listing([], NYAASI_ENDPOINT, [])

def test_unfamiliar_field():
    warnings.warn(NyaaFormatWarning(NYAASI_ENDPOINT, 'get_resource', 'private', 'private', resource_id=42))

def test_parse():
    raise NyaaParseError(SUKEBEI_ENDPOINT, 'get_resource', 'private', resource_id=43)

def test_connect():
    url = SUKEBEI_ENDPOINT + '/?q=private&p=7'
    raise requests.ConnectTimeout(url, request=requests.Request('GET', url).prepare())

def test_status():
    url = NYAASI_ENDPOINT + '/view/902?private'
    response = requests.Response()
    response.status_code = 503
    response.request = requests.Request('GET', url).prepare()
    raise requests.HTTPError(url, response=response)

def test_no_request():
    raise requests.ConnectionError('private')

@pytest.mark.parametrize('query', ['private'])
def test_assertion(query):
    os.write(1, b'private')
    assert False, query

@pytest.fixture
def site_responses():
    response = requests.Response()
    response.url = SUKEBEI_ENDPOINT + '/?q=private&p=9'
    return [response]

def test_observed_page(site_responses):
    assert False, 'private'
""", '-s')
    assert result.returncode != 0
    assert '8 failed' in result.stdout, result.stdout
    assert 'nyaa.si search SiteMismatch missing response' in result.stdout
    assert 'nyaa.si get_resource resource=42 NyaaFormatWarning unknown label' in result.stdout
    assert 'sukebei.nyaa.si get_resource resource=43 NyaaParseError' in result.stdout
    assert 'sukebei.nyaa.si search page=7 ConnectTimeout' in result.stdout
    assert 'nyaa.si get_resource resource=902 HTTPError status=503' in result.stdout
    assert 'ConnectionError' in result.stdout
    assert 'sukebei.nyaa.si search page=9 AssertionError' in result.stdout
    assert 'test_assertion' in result.stdout and 'AssertionError' in result.stdout
    assert 'private' not in result.stdout


@pytest.mark.parametrize('option', ['--collect-only', '-p no:tools.live_report'])
def test_missing_report_cannot_pass(tmp_path, option):
    result = _run(tmp_path, """
def test_healthy():
    pass
""", option)
    assert result.returncode != 0, result.stdout
    assert 'Live test report unavailable' in result.stdout


def test_interruption_after_a_pass(tmp_path):
    result = _run(tmp_path, """
def test_first():
    pass

def test_abort():
    pytest.exit('private')
""")
    assert result.returncode != 0
    assert 'pytest exit=2' in result.stdout and '1 passed' in result.stdout, result.stdout
    assert 'private' not in result.stdout


def test_live_command_stays_serial(tmp_path):
    result = _run(tmp_path, """
def test_one_process(worker_id):
    assert worker_id == 'master'
""", '-n 2')
    assert result.returncode == 0, result.stdout
    assert result.stdout.count('1 passed') == 1, result.stdout
