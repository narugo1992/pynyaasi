import gc
import threading
import weakref
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.utils import get_session, configure_http_backend


class _CustomSession(requests.Session):
    pass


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
        before = get_session()
        configure_http_backend(_CustomSession)
        session = get_session()
        assert isinstance(session, _CustomSession)
        assert session is not before
        assert get_session() is session

    def test_one_session_per_thread(self):
        client = NyaaSiClient()
        with ThreadPoolExecutor(max_workers=1) as pool:
            session = pool.submit(get_session).result()
            assert client.session is not session
            assert pool.submit(lambda: client.session).result() is session

    def test_successive_threads_start_with_fresh_sessions(self):
        client = NyaaSiClient()

        def use_session():
            session = client.session
            assert session is get_session()
            assert 'X-Worker' not in session.headers
            session.headers['X-Worker'] = 'previous worker'
            return session

        sessions = []
        for _ in range(24):
            # Shut down each worker before starting the next, allowing thread IDs to be reused.
            with ThreadPoolExecutor(max_workers=1) as pool:
                sessions.append(pool.submit(use_session).result())

        assert len(set(sessions)) == 24

    def test_finished_thread_releases_its_session(self):
        # Check the lifetime even on systems that never reuse a thread ID during the test.
        with ThreadPoolExecutor(max_workers=1) as pool:
            session_ref = pool.submit(lambda: weakref.ref(get_session())).result()
            assert session_ref() is not None

        gc.collect()
        assert session_ref() is None

    def test_backend_change_reaches_running_worker(self):
        client = NyaaSiClient()
        supplied = requests.Session()
        explicit = NyaaSiClient(session=supplied)
        with ThreadPoolExecutor(max_workers=1) as pool:
            before = pool.submit(lambda: client.session).result()
            configure_http_backend(_CustomSession)
            after = pool.submit(lambda: client.session).result()
            assert isinstance(after, _CustomSession)
            assert after is not before
            assert pool.submit(get_session).result() is after
            assert pool.submit(lambda: explicit.session).result() is supplied

            configure_http_backend(_CustomSession)
            assert pool.submit(get_session).result() is not after

    def test_backend_change_during_session_creation(self):
        started = threading.Event()
        resume = threading.Event()

        def factory():
            started.set()
            assert resume.wait(timeout=10)
            return _CustomSession()

        configure_http_backend(factory)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(get_session)
            assert started.wait(timeout=10)
            configure_http_backend()
            resume.set()
            assert isinstance(pending.result(), _CustomSession)
            assert not isinstance(pool.submit(get_session).result(), _CustomSession)
