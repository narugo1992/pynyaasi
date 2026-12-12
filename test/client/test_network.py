import threading
import time

import pytest
import requests

from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import configure_http_backend, create_session, DEFAULT_TIMEOUT
from test.testings.local_server import Reply

_NO_RESULTS = Reply(body='<html><body><div class="container"><h3>No results found</h3></div></body></html>')


class _RecordingSession(requests.Session):
    """A session which notes which thread sends each request through it."""

    def __init__(self, log):
        super().__init__()
        self.trust_env = False
        self._log = log

    def request(self, method, url, *args, **kwargs):
        self._log.append((threading.get_ident(), self, kwargs.get('timeout')))
        return super().request(method, url, *args, **kwargs)


def _local_client(url, client_class=NyaaSiClient):
    # a client of a site which lives on 127.0.0.1, subclassing is how a client of a site is defined
    return type('LocalClient', (client_class,), {'__endpoint__': url})


@pytest.fixture()
def log():
    log = []
    configure_http_backend(lambda: _RecordingSession(log))
    try:
        yield log
    finally:
        configure_http_backend()


@pytest.mark.unittest
class TestClientNetwork:
    @pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
    def test_default_timeout(self, local_server, log, client_class):
        client = _local_client(local_server.url, client_class)()
        assert client.timeout == DEFAULT_TIMEOUT
        local_server.script(_NO_RESULTS)
        list(client.iter_items_by_page())
        assert [timeout for _, _, timeout in log] == [DEFAULT_TIMEOUT]

    def test_every_request_has_the_timeout(self, local_server, log):
        client = _local_client(local_server.url)(timeout=7)
        local_server.script(_NO_RESULTS, Reply(404))
        list(client.iter_items_by_page())
        with pytest.raises(requests.HTTPError):
            client.get_resource(1)
        assert [timeout for _, _, timeout in log] == [7, 7]

    def test_a_stalled_site_times_out(self, local_server):
        session = create_session()
        session.trust_env = False
        client = _local_client(local_server.url)(session=session, timeout=0.3)
        local_server.script(Reply(delay=3))
        start = time.monotonic()
        with pytest.raises(requests.Timeout):
            client.get_resource(1)
        # a read timeout is not retried, it would multiply the wait
        assert time.monotonic() - start < 2
        assert len(local_server.requests) == 1

    def test_one_session_per_thread(self, local_server, log):
        client = _local_client(local_server.url)()
        local_server.script(_NO_RESULTS)

        list(client.iter_items_by_page())
        thread = threading.Thread(target=lambda: list(client.iter_items_by_page()))
        thread.start()
        thread.join()

        (main_thread, main_session, _), (other_thread, other_session, _) = log
        assert main_thread != other_thread
        assert main_session is not other_session
        assert client.session is main_session

    def test_backend_configured_after_the_client(self, local_server):
        client = _local_client(local_server.url)()
        log = []
        configure_http_backend(lambda: _RecordingSession(log))
        try:
            local_server.script(_NO_RESULTS)
            list(client.iter_items_by_page())
        finally:
            configure_http_backend()
        assert len(log) == 1

    def test_a_given_session_is_always_used(self, local_server):
        log = []
        session = _RecordingSession(log)
        client = _local_client(local_server.url)(session=session)
        local_server.script(_NO_RESULTS)

        list(client.iter_items_by_page())
        thread = threading.Thread(target=lambda: list(client.iter_items_by_page()))
        thread.start()
        thread.join()

        assert [s for _, s, _ in log] == [session, session]
        assert client.session is session
