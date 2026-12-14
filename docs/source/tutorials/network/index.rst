Timeouts, retries and threads
=============================

The sites are slow now and then, they refuse a client which asks too fast, and a connection may stall. ``pynyaasi``
deals with this by default, and every part of it can be changed.

.. _client-read-timeouts:

Timeouts
--------

Both clients use :data:`pynyaasi.utils.session.DEFAULT_TIMEOUT` unless you supply
a timeout. The default allows 10 seconds to connect and 30 seconds between reads.
A response can take longer overall if the server keeps sending data.

Pass one number for both limits, a pair for separate limits or ``None`` to disable them.

.. doctest::

    >>> from pynyaasi.nyaasi import NyaaSiClient
    >>> NyaaSiClient().timeout
    (10.0, 30.0)
    >>> NyaaSiClient(timeout=60).timeout
    60
    >>> NyaaSiClient(timeout=(5, 120)).timeout
    (5, 120)
    >>> NyaaSiClient(timeout=None).timeout is None
    True

With the default session, the same rules apply to listings and detail pages.

* A timeout waiting for response headers raises ``requests.ReadTimeout``,
  a subclass of :exc:`requests.Timeout`.
* After Requests receives the HTTP 200 headers, a timeout waiting for the first
  or a later byte of the body raises :exc:`requests.ConnectionError`. Catching
  only ``requests.Timeout`` misses this case.

Catch both exceptions if you want to report a failed lookup. A connection error can
also mean that the server closed the connection. For a listing, consume the iterator
inside the ``try`` block so the handler covers the request.

.. code-block:: python

    import requests
    from pynyaasi.nyaasi import NyaaSiClient

    client = NyaaSiClient(timeout=(5, 10))
    try:
        rows = list(client.iter_items_by_page('fire force'))
    except (requests.Timeout, requests.ConnectionError) as error:
        print(f"Could not fetch the page ({type(error).__name__})")
    else:
        print(f"Found {len(rows)} items on this page")

Retries
-------

The sessions which the clients use by default come from :func:`pynyaasi.utils.session.create_session`. A request is sent again,
up to 3 times, when

* the client cannot establish a connection, or
* the site answers ``429 Too Many Requests``, ``500``, ``502``, ``503`` or ``504``.

Before each retry the session waits for what the ``Retry-After`` header of the answer asks, 60 seconds at most, or
else 0, 2, 4 seconds. When the retries run out the last answer is returned, and the client raises
:class:`requests.HTTPError` as usual.

Not retried:

* ``403`` and ``404``. The client raises :class:`requests.HTTPError` for these responses.
  The one exception is a 403 with the site's page-limit message during automatic
  pagination (see :ref:`site limits <site-limits>`).
* a read timeout, whether waiting for headers or reading the body.

The retries are set with :func:`pynyaasi.utils.session.configure_http_backend` for
clients without an explicit session. An existing client picks up the new factory
the next time you access its session.

.. doctest::

    >>> from pynyaasi.nyaasi import NyaaSiClient
    >>> from pynyaasi.utils import configure_http_backend, create_session
    >>> client = NyaaSiClient()
    >>> def factory():
    ...     session = create_session(retries=5, backoff_factor=2.0)
    ...     session.proxies = {'https': 'http://127.0.0.1:3128'}
    ...     return session
    >>> try:
    ...     configure_http_backend(factory)
    ...     print(client.session.proxies['https'])
    ...     print(client.session.get_adapter('https://').max_retries.total)
    ...     configure_http_backend(lambda: create_session(retries=0))
    ...     print(client.session.get_adapter('https://').max_retries.total)
    ... finally:
    ...     configure_http_backend()
    http://127.0.0.1:3128
    5
    0

Calling :func:`pynyaasi.utils.session.configure_http_backend` resets the default sessions in all threads.
Even a worker that already has a client will use the new factory on its next session lookup. A lookup
already in progress can finish with the previous factory. Calling the function without arguments restores
the default factory.

Threads
-------

A :class:`requests.Session` is not guaranteed to be thread-safe. A client created without a session therefore looks up
the session of the current thread (:func:`pynyaasi.utils.session.get_session`) for every request, so one client can be shared by
several threads:

.. code-block:: python

    from concurrent.futures import ThreadPoolExecutor

    from pynyaasi.nyaasi import NyaaSiClient

    client = NyaaSiClient()
    with ThreadPoolExecutor(4) as pool:
        resources = list(pool.map(client.get_resource, [1174590, 1639366, 915257]))

Each worker reuses its session across tasks, including any cookies or headers set by an earlier task.
When the worker exits, the library releases its reference to that session. A new worker starts with a fresh
session even if it gets the same thread identifier. If you supply a custom factory, have it create a new
session on each call.

A session given to the constructor (``NyaaSiClient(session=...)``) is used as it is by every thread, without retries
unless it has its own. Changing the backend leaves that session alone. It is yours to keep it safe.
