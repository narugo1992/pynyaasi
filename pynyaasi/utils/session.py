"""
The HTTP sessions of the clients: a timeout for every request, retries of what may pass a moment later, and one
session per thread.

* :data:`DEFAULT_TIMEOUT` - The timeout which the clients give to every request by default
* :func:`create_session` - A session which retries refusals that may pass (429 and 5xx) and refused connections
* :func:`configure_http_backend` - Choose the factory of the sessions which the clients use
* :func:`get_session` - The session of the current thread
"""
import threading
from functools import lru_cache
from typing import Callable, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BACKEND_FACTORY_T = Callable[[], requests.Session]

#: The timeout of every request of the clients by default, in seconds: 10 to connect, 30 to wait for the answer.
#: It is the ``timeout`` of :mod:`requests`, see :class:`pynyaasi.client.client.BaseClient`.
DEFAULT_TIMEOUT = (10.0, 30.0)

#: The answers which may pass when they are asked again a moment later.
#: ``403`` is not one of them, it is how the sites end a listing.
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
    Create a :class:`requests.Session` which retries what may pass a moment later.

    This is the factory of the sessions which the clients use by default, see :func:`configure_http_backend`.
    A ``GET`` is sent again, up to ``retries`` times, when

    * the connection fails (refused, reset, DNS, connect timeout);
    * the site answers ``429 Too Many Requests`` or a 5xx (:data:`RETRY_STATUSES`).

    Before each retry the session waits for what the ``Retry-After`` header of the answer asks (at most
    ``max_retry_after`` seconds), else ``backoff_factor * 2 ** (n - 1)`` seconds, no wait before the first retry.
    When the retries run out, the last answer is returned as it is, so that
    :meth:`requests.Response.raise_for_status` raises the usual :class:`requests.HTTPError`.

    A read timeout is **not** retried: a site which does not answer would multiply the wait by the number of retries.
    It is raised as :class:`requests.Timeout`.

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


_GLOBAL_BACKEND_FACTORY: BACKEND_FACTORY_T = create_session


def configure_http_backend(backend_factory: BACKEND_FACTORY_T = create_session) -> None:
    """
    Configure the HTTP backend by providing a ``backend_factory``.

    Every request that the clients of ``pynyaasi`` make, unless a session is given to the client explicitly,
    goes through a :class:`requests.Session` created by this factory. This is useful when a script runs in an
    environment which needs a custom configuration, such as a proxy or custom certificates.

    Since :class:`requests.Session` is not guaranteed to be thread-safe, :func:`get_session` creates one session
    per thread, all of them from the same factory. They are cached (up to 128, to avoid leaking memory when
    thousands of threads are spawned), and the cache is cleared whenever this function is called.

    See `this issue <https://github.com/psf/requests/issues/2766>`_ to know more about the thread-safety of ``requests``.

    :param backend_factory: A callable which returns a new :class:`requests.Session`.
    :type backend_factory: Callable[[], requests.Session]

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
    """
    global _GLOBAL_BACKEND_FACTORY
    _GLOBAL_BACKEND_FACTORY = backend_factory
    _get_session_from_cache.cache_clear()


def get_session() -> requests.Session:
    """
    Get a :class:`requests.Session` of the current thread, created by the factory given to :func:`configure_http_backend`.

    The session is created on the first call in each thread and reused afterwards, see :func:`configure_http_backend`.

    :return: The session of the current thread.
    :rtype: requests.Session
    """
    return _get_session_from_cache(thread_ident=threading.get_ident())


@lru_cache(maxsize=128)
def _get_session_from_cache(thread_ident: int) -> requests.Session:
    """
    Create a new session per thread using global factory. Using LRU cache (maxsize 128) to avoid memory leaks when
    using thousands of threads. Cache is cleared when `configure_http_backend` is called.
    """
    _ = thread_ident
    return _GLOBAL_BACKEND_FACTORY()
