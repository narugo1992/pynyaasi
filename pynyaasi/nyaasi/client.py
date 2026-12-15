"""Connect the shared search and resource APIs to nyaa.si."""

from typing import Optional

import requests

from .enum import NYAASI_ENDPOINT, FilterType, CategoryType
from ..client import BaseClient
from ..utils import DEFAULT_TIMEOUT
from ..utils.session import _Timeout


class NyaaSiClient(BaseClient):
    """
    Search nyaa.si and read individual resource pages.

    Use :meth:`~pynyaasi.client.client.BaseClient.iter_items` for a lazy
    search, :meth:`~pynyaasi.client.client.BaseClient.iter_items_by_page`
    for one page and :meth:`~pynyaasi.client.client.BaseClient.get_resource`
    for details. Choose filters and categories from :mod:`pynyaasi.nyaasi`.

    :param session: The session for every request. The default, ``None``,
        uses the configured session for the current thread. A supplied
        session keeps its own adapters and retry policy.
    :type session: requests.Session, optional
    :param timeout: Seconds, a ``(connect, read)`` pair, or ``None`` to wait
        indefinitely. Defaults to :data:`~pynyaasi.utils.session.DEFAULT_TIMEOUT`.
    :type timeout: float or tuple[float, float] or None, optional

    Example::

        >>> from pynyaasi.nyaasi import NyaaSiClient, CategoryType
        >>> client = NyaaSiClient(timeout=(5, 20))
        >>> hits = client.iter_items(category=CategoryType.ANIME_RAW)
        >>> iter(hits) is hits
        True

    Consume the iterator to send a request.

    .. code-block:: python

        from pynyaasi.nyaasi import NyaaSiClient, CategoryType

        client = NyaaSiClient()
        for row in client.iter_items_by_page('fire force', category=CategoryType.ANIME_RAW):
            print(row.id, row.title)
    """

    __endpoint__ = NYAASI_ENDPOINT
    __filter_class__ = FilterType
    __default_filter__ = FilterType.NO_FILTER
    __category_class__ = CategoryType
    __default_category__ = CategoryType.ALL_CATEGORIES

    def __init__(self, session: Optional[requests.Session] = None, timeout: _Timeout = DEFAULT_TIMEOUT) -> None:
        """Set the HTTP options for nyaa.si without opening a connection."""
        BaseClient.__init__(self, session, timeout)
