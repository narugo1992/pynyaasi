import time

import pytest
import requests

from pynyaasi.utils import create_session
from test.testings.local_server import Reply, closed_port_url


def _session(**kwargs) -> requests.Session:
    session = create_session(**kwargs)
    # talk to 127.0.0.1 directly, whatever proxy the environment configures
    session.trust_env = False
    return session


@pytest.mark.unittest
class TestCreateSession:
    @pytest.mark.parametrize('status', [429, 500, 502, 503, 504])
    def test_retries_a_refusal_which_may_pass(self, local_server, status):
        local_server.script(Reply(status, headers={'Retry-After': '0'}), Reply(200, body='ok'))
        resp = _session().get(local_server.url)
        assert resp.status_code == 200
        assert resp.text == 'ok'
        assert len(local_server.requests) == 2

    def test_gives_the_last_answer_back_when_retries_run_out(self, local_server):
        local_server.script(Reply(503, headers={'Retry-After': '0'}))
        resp = _session(retries=2, backoff_factor=0).get(local_server.url)
        # the answer is returned, so that raise_for_status() raises the usual HTTPError
        assert resp.status_code == 503
        assert len(local_server.requests) == 3
        with pytest.raises(requests.HTTPError):
            resp.raise_for_status()

    @pytest.mark.parametrize('status', [403, 404])
    def test_does_not_retry_a_final_answer(self, local_server, status):
        # 403 is how the site ends a listing, it must come back at once
        local_server.script(Reply(status))
        resp = _session().get(local_server.url)
        assert resp.status_code == status
        assert len(local_server.requests) == 1

    def test_no_retries(self, local_server):
        local_server.script(Reply(503, headers={'Retry-After': '0'}))
        assert _session(retries=0).get(local_server.url).status_code == 503
        assert len(local_server.requests) == 1

    def test_backs_off_without_retry_after(self, local_server):
        local_server.script(Reply(500), Reply(500), Reply(200))
        start = time.monotonic()
        assert _session(backoff_factor=0.2).get(local_server.url).status_code == 200
        # no sleep before the first retry, then backoff_factor * 2
        assert time.monotonic() - start >= 0.35
        assert len(local_server.requests) == 3

    def test_retry_after_is_capped(self, local_server):
        local_server.script(Reply(429, headers={'Retry-After': '3600'}), Reply(200))
        start = time.monotonic()
        assert _session(max_retry_after=0.2).get(local_server.url).status_code == 200
        assert 0.15 <= time.monotonic() - start < 5

    def test_retry_after_is_respected(self, local_server):
        local_server.script(Reply(503, headers={'Retry-After': '1'}), Reply(200))
        start = time.monotonic()
        assert _session().get(local_server.url).status_code == 200
        assert time.monotonic() - start >= 0.9

    def test_retries_a_refused_connection(self):
        start = time.monotonic()
        with pytest.raises(requests.ConnectionError):
            _session(retries=2, backoff_factor=0.2).get(closed_port_url(), timeout=5)
        # retried: no sleep, then 0.4 s
        assert time.monotonic() - start >= 0.35
