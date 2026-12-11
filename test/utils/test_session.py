import threading

import pytest
import requests

from pynyaasi.utils import get_session, configure_http_backend


@pytest.fixture(autouse=True)
def _restore_backend():
    yield
    configure_http_backend()


@pytest.mark.unittest
class TestUtilsSession:
    def test_default_backend(self):
        session = get_session()
        assert isinstance(session, requests.Session)
        # the session of a thread is reused
        assert get_session() is session

    def test_configure_http_backend(self):
        class _MySession(requests.Session):
            pass

        before = get_session()
        configure_http_backend(_MySession)
        session = get_session()
        assert isinstance(session, _MySession)
        assert session is not before
        assert get_session() is session

    def test_one_session_per_thread(self):
        sessions = []
        thread = threading.Thread(target=lambda: sessions.append(get_session()))
        thread.start()
        thread.join()

        assert len(sessions) == 1
        assert sessions[0] is not get_session()
