"""
The HTTP sessions of the clients share a configurable factory.

* :data:`DEFAULT_TIMEOUT` sets the connect and read timeouts in seconds.
* :func:`create_session` configures retries for transient failures.
* :func:`configure_http_backend` selects a session factory for all threads.
* :func:`get_session` reuses a session within the current thread.
"""
import threading
from typing import Callable, Optional, Tuple, Union

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BACKEND_FACTORY_T = Callable[[], requests.Session]
_Timeout = Optional[Union[float, Tuple[float, float]]]

#: The default ``(connect, read)`` timeouts in seconds for :class:`pynyaasi.client.client.BaseClient`.
#: The read timeout limits each wait for data, so the entire response can take longer.
DEFAULT_TIMEOUT = (10.0, 30.0)

#: HTTP status codes explicitly eligible for retries. The client handles page-limit 403s separately.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class _CappedRetry(Retry):
    """A :class:`urllib3.util.retry.Retry` which does not wait longer than ``max_retry_after`` for ``Retry-After``."""

    def __init__(self, *args, max_retry_after: float = 60.0, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_retry_after = max_retry_after

    def new(self, **kwargs) -> '_CappedRetry':
        # urllib3 creates a new Retry after every attempt, from the arguments of Retry itself only
        retry = super().new(**kwargs)
        retry.max_retry_after = self.max_retry_after
        return retry

    def get_retry_after(self, response) -> Optional[float]:
        seconds = super().get_retry_after(response)
        return None if seconds is None else min(seconds, self.max_retry_after)


def create_session(retries: int = 3, backoff_factor: float = 1.0, max_retry_after: float = 60.0) -> requests.Session:
    """
    Create a :class:`requests.Session` that retries transient failures.

    Both clients use this factory by default. Change it with :func:`configure_http_backend`.
    The adapter retries ``GET`` and ``HEAD`` up to ``retries`` times when

    * a new connection fails, for example during DNS resolution or a connect timeout, or
    * the status appears in :data:`RETRY_STATUSES`.

    The adapter honours ``Retry-After`` up to ``max_retry_after`` seconds. Otherwise
    the first retry is immediate and subsequent retries use exponential backoff.
    When status retries run out, the client calls :meth:`requests.Response.raise_for_status`
    on the last response and propagates :class:`requests.HTTPError`.

    A read timeout does not trigger a retry. If the wait for response headers
    times out, Requests raises ``requests.ReadTimeout``, a subclass of :exc:`requests.Timeout`.
    A timeout while reading the body of a successful response raises
    :exc:`requests.ConnectionError`, which can also indicate other connection failures.
    See :ref:`how to handle both exceptions <client-read-timeouts>`.

    :param retries: How many times a request is sent again, defaults to ``3``. ``0`` disables the retries.
    :type retries: int, optional
    :param backoff_factor: The base of the exponential wait between two retries in seconds, defaults to ``1.0``.
    :type backoff_factor: float, optional
    :param max_retry_after: The longest wait in seconds which ``Retry-After`` may ask for, defaults to ``60.0``.
    :type max_retry_after: float, optional
    :return: A new session.
    :rtype: requests.Session

    Example::

        >>> from pynyaasi.utils import configure_http_backend, create_session
        >>>
        >>> # more patient than the default
        >>> configure_http_backend(lambda: create_session(retries=5, backoff_factor=2.0))
        >>>
        >>> # no retries at all
        >>> configure_http_backend(lambda: create_session(retries=0))
        >>>
        >>> # back to the default
        >>> configure_http_backend()
    """
    retry = _CappedRetry(
        total=retries,
        connect=retries,
        read=False,
        status=retries,
        backoff_factor=backoff_factor,
        status_forcelist=RETRY_STATUSES,
        allowed_methods=frozenset({'GET', 'HEAD'}),
        respect_retry_after_header=True,
        raise_on_status=False,
        max_retry_after=max_retry_after,
    )
    adapter = HTTPAdapter(max_retries=retry)

    session = requests.Session()
    session.mount('http://', adapter)
    session.mount('https://', adapter)
    return session


_HTTP_BACKEND: Tuple[BACKEND_FACTORY_T, threading.local] = (create_session, threading.local())


def configure_http_backend(backend_factory: BACKEND_FACTORY_T = create_session) -> None:
    """
    Set the session factory for all clients that use the default HTTP backend.

    Every request that the clients of ``pynyaasi`` make, unless a session is given to the client explicitly,
    goes through a :class:`requests.Session` created by this factory. This is useful when a script runs in an
    environment which needs a custom configuration, such as a proxy or custom certificates.

    Each call resets the default sessions for all threads, even when the factory stays the same.
    An existing client picks up the new factory on its next session lookup. A lookup already in progress
    can finish using the old factory without affecting subsequent lookups.

    See `this issue <https://github.com/psf/requests/issues/2766>`_ to know more about the thread-safety of ``requests``.

    :param backend_factory: A callable that returns a fresh :class:`requests.Session` for each thread.
        Defaults to :func:`create_session`.
    :type backend_factory: Callable[[], requests.Session], optional
    :return: None.
    :rtype: None

    Example::

        >>> import requests
        >>> from pynyaasi.utils import configure_http_backend, get_session
        >>>
        >>> # a factory which returns a Session with a proxy
        >>> def backend_factory() -> requests.Session:
        ...     session = requests.Session()
        ...     session.proxies = {"http": "http://10.10.1.10:3128", "https": "http://10.10.1.10:3128"}
        ...     return session
        >>>
        >>> # set it as the default session factory
        >>> configure_http_backend(backend_factory=backend_factory)
        >>>
        >>> # the clients use get_session() unless they are given a session
        >>> session = get_session()
        >>> configure_http_backend()
        >>> get_session() is session
        False
    """
    global _HTTP_BACKEND
    _HTTP_BACKEND = (backend_factory, threading.local())


def get_session() -> requests.Session:
    """
    Return the default HTTP session for the current thread.

    The first call in a thread creates a session. Further calls reuse it until the thread exits or
    :func:`configure_http_backend` resets the backend. A new thread gets its own session even if the
    operating system reuses a thread identifier.

    A custom factory runs only when a session is needed. Exceptions from the
    factory propagate to the caller and a later lookup can try again.

    :return: The session of the current thread.
    :rtype: requests.Session

    Example::

        >>> from pynyaasi.utils import get_session
        >>> session = get_session()
        >>> get_session() is session
        True
    """
    # Keep an in-flight factory call paired with its own storage if the backend changes.
    factory, sessions = _HTTP_BACKEND
    if not hasattr(sessions, 'session'):
        sessions.session = factory()
    return sessions.session
