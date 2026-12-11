from typing import Optional

import requests

from .enum import SUKEBEI_ENDPOINT, FilterType, CategoryType
from ..client import BaseClient
from ..utils import DEFAULT_TIMEOUT


class SukebeiClient(BaseClient):
    """
    A client class for accessing the sukebei.nyaa.si website.

    The `SukebeiClient` class is a subclass of `BaseClient` and provides specific functionality for accessing the sukebei.nyaa.si website, which hosts adult content.

    :param session: The session of every request, defaults to ``None`` (the session of the current thread,
        with retries), see :class:`pynyaasi.client.client.BaseClient`.
    :type session: requests.Session, optional
    :param timeout: The ``timeout`` of every request, defaults to :data:`pynyaasi.utils.session.DEFAULT_TIMEOUT`.
    :type timeout: float or Tuple[float, float] or None, optional

    :ivar __endpoint__: The base endpoint URL for the sukebei.nyaa.si website.
    :vartype __endpoint__: str
    :ivar __filter_class__: The available filter options for search queries on sukebei.nyaa.si.
    :vartype __filter_class__: pynyaasi.sukebei.enum.FilterType
    :ivar __default_filter__: The default filter option for search queries on sukebei.nyaa.si.
    :vartype __default_filter__: pynyaasi.sukebei.enum.FilterType
    :ivar __category_class__: The available category options for search queries on sukebei.nyaa.si.
    :vartype __category_class__: pynyaasi.sukebei.enum.CategoryType
    :ivar __default_category__: The default category option for search queries on sukebei.nyaa.si.
    :vartype __default_category__: pynyaasi.sukebei.enum.CategoryType
    """

    __endpoint__ = SUKEBEI_ENDPOINT
    __filter_class__ = FilterType
    __default_filter__ = FilterType.NO_FILTER
    __category_class__ = CategoryType
    __default_category__ = CategoryType.ALL_CATEGORIES

    def __init__(self, session: Optional[requests.Session] = None, timeout=DEFAULT_TIMEOUT):
        """
        Initialize a new client of sukebei.nyaa.si.

        :param session: The session of every request, defaults to ``None`` (the session of the current thread,
            with retries), see :class:`pynyaasi.client.client.BaseClient`.
        :type session: requests.Session, optional
        :param timeout: The ``timeout`` of every request, defaults to :data:`pynyaasi.utils.session.DEFAULT_TIMEOUT`.
        :type timeout: float or Tuple[float, float] or None, optional
        """
        BaseClient.__init__(self, session, timeout)
