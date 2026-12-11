from typing import Optional

import requests

from .enum import NYAASI_ENDPOINT, FilterType, CategoryType
from ..client import BaseClient
from ..utils import DEFAULT_TIMEOUT


class NyaaSiClient(BaseClient):
    """
    A client class for accessing the nyaa.si website.

    The `NyaaSiClient` class is a subclass of `BaseClient` and provides specific functionality for accessing the nyaa.si website.

    :param session: The session of every request, defaults to ``None`` (the session of the current thread,
        with retries), see :class:`pynyaasi.client.client.BaseClient`.
    :type session: requests.Session, optional
    :param timeout: The ``timeout`` of every request, defaults to :data:`pynyaasi.utils.session.DEFAULT_TIMEOUT`.
    :type timeout: float or Tuple[float, float] or None, optional

    :ivar __endpoint__: The base endpoint URL for the nyaa.si website.
    :vartype __endpoint__: str
    :ivar __filter_class__: The available filter options for search queries on nyaa.si.
    :vartype __filter_class__: pynyaasi.nyaasi.enum.FilterType
    :ivar __default_filter__: The default filter option for search queries on nyaa.si.
    :vartype __default_filter__: pynyaasi.nyaasi.enum.FilterType
    :ivar __category_class__: The available category options for search queries on nyaa.si.
    :vartype __category_class__: pynyaasi.nyaasi.enum.CategoryType
    :ivar __default_category__: The default category option for search queries on nyaa.si.
    :vartype __default_category__: pynyaasi.nyaasi.enum.CategoryType
    """

    __endpoint__ = NYAASI_ENDPOINT
    __filter_class__ = FilterType
    __default_filter__ = FilterType.NO_FILTER
    __category_class__ = CategoryType
    __default_category__ = CategoryType.ALL_CATEGORIES

    def __init__(self, session: Optional[requests.Session] = None, timeout=DEFAULT_TIMEOUT):
        """
        Initialize a new client of nyaa.si.

        :param session: The session of every request, defaults to ``None`` (the session of the current thread,
            with retries), see :class:`pynyaasi.client.client.BaseClient`.
        :type session: requests.Session, optional
        :param timeout: The ``timeout`` of every request, defaults to :data:`pynyaasi.utils.session.DEFAULT_TIMEOUT`.
        :type timeout: float or Tuple[float, float] or None, optional
        """
        BaseClient.__init__(self, session, timeout)
