import time

import pytest
import requests

from pynyaasi.utils import create_session
from test.testings.local_server import Reply


def _session() -> requests.Session:
    session = create_session(retries=3)
    # talk to 127.0.0.1 directly, whatever proxy the environment configures
    session.trust_env = False
    return session


@pytest.mark.unittest
class TestReadTimeout:
    def test_times_out_before_the_headers(self, local_server):
        # the site accepts the connection and then says nothing
        local_server.script(Reply(200, delay=2))
        start = time.monotonic()
        with pytest.raises(requests.Timeout):
            _session().get(local_server.url, timeout=(1, 0.2))
        # it gave up on the read limit, it did not wait for the 2 second delay
        assert time.monotonic() - start < 1.5
        assert len(local_server.requests) == 1

    def test_times_out_during_the_body(self, local_server):
        # headers and half the body arrive, then the site stalls
        local_server.script(Reply(200, body='x' * 4000, body_delay=2))
        start = time.monotonic()
        with pytest.raises(requests.ReadTimeout):
            _session().get(local_server.url, timeout=(1, 0.2))
        assert time.monotonic() - start < 1.5
        assert len(local_server.requests) == 1

    def test_a_mid_body_timeout_is_a_timeout(self, local_server):
        # callers which catch requests.Timeout see both cases
        local_server.script(Reply(200, body='x' * 4000, body_delay=2))
        with pytest.raises(requests.Timeout):
            _session().get(local_server.url, timeout=(1, 0.2))
