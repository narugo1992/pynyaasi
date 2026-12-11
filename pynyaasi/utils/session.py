import threading
from functools import lru_cache
from typing import Callable

import requests

BACKEND_FACTORY_T = Callable[[], requests.Session]
_GLOBAL_BACKEND_FACTORY: BACKEND_FACTORY_T = requests.session


def configure_http_backend(backend_factory: BACKEND_FACTORY_T = requests.Session) -> None:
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
