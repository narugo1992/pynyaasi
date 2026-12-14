"""Search either site and read resource details through a shared HTTP client.

:class:`BaseClient` implements lazy listings and individual lookups. Each site supplies
its own endpoint and enums. A listing yields :class:`ListItem` objects, while a detail
request returns a :class:`ResourceItem`.
"""

import base64
import re
import warnings
from contextvars import ContextVar
from dataclasses import dataclass
from enum import Enum
from itertools import chain
from typing import Iterator, Optional, Tuple, Type, Union, cast
from urllib.parse import SplitResult, parse_qs, urljoin, urlsplit

import requests
from lxml.etree import ParserError
from pyquery import PyQuery as pq

from .directory import DirectoryTreeNode, Directory, File
from .enum import SortBy, Order
from .size import SizeProxy
from ..utils import load_text_from_enum, get_session, unix_timestamp_to_datetime, DEFAULT_TIMEOUT

_PAGE_LIMIT = "You've exceeded the maximum number of pages. Please make your search query less broad."


@dataclass
class _PageRequest:
    """Keep completion with the request when wrappers filter or rebuild the rows."""
    client: 'BaseClient'
    args: tuple
    last: bool = False


# Only active while iter_items asks for the first row. Nested walks get their own request.
_page_request = ContextVar('pynyaasi_page_request', default=None)


def _page_context(site: str, operation: str, page: Optional[int], resource_id: Optional[int]) -> str:
    """Identify a response without including a search term or any page content."""
    context = [site, operation]
    if page is not None:
        context.append(f'page {page}')
    if resource_id is not None:
        context.append(f'resource {resource_id}')
    return ' '.join(context)


class NyaaParseError(Exception):
    """
    The site returned a successful response that the client could not interpret.

    Catch this exception to distinguish a failed lookup from an empty search. Its attributes
    describe the requested page without exposing the search terms or the response body.

    :param site: The client's base URL.
    :type site: str
    :param operation: The operation, ``search`` or ``get_resource``.
    :type operation: str
    :param reason: What prevented the client from reading the page.
    :type reason: str
    :param page: The search page number, defaults to ``None`` for a detail lookup.
    :type page: int, optional
    :param resource_id: The resource ID if known, defaults to ``None``.
    :type resource_id: int, optional

    :ivar site: The requested site's base URL.
    :vartype site: str
    :ivar operation: The failing operation, ``search`` or ``get_resource``.
    :vartype operation: str
    :ivar reason: The explanation of the parsing failure.
    :vartype reason: str
    :ivar page: The search page, or ``None`` for a direct detail lookup.
    :vartype page: Optional[int]
    :ivar resource_id: The resource ID if known, otherwise ``None``.
    :vartype resource_id: Optional[int]

    Example::

        >>> from pynyaasi.client import NyaaParseError
        >>> error = NyaaParseError('https://nyaa.si', 'search', 'Unexpected redirect', page=2)
        >>> error.page
        2
    """

    def __init__(self, site: str, operation: str, reason: str, *, page: Optional[int] = None,
                 resource_id: Optional[int] = None):
        """Identify the failing page without including its contents in the message."""
        self.site = site
        self.operation = operation
        self.reason = reason
        self.page = page
        self.resource_id = resource_id
        # Exception uses args to reconstruct the object when it crosses a process boundary.
        super().__init__(site, operation, reason)

    def __str__(self) -> str:
        """
        Describe the operation and the page that failed.

        :return: The site, operation, available identifiers and reason.
        :rtype: str

        Example::

            >>> from pynyaasi.client import NyaaParseError
            >>> error = NyaaParseError('https://nyaa.si', 'search', 'Unexpected redirect', page=2)
            >>> str(error)
            'https://nyaa.si search page 2: Unexpected redirect'
        """
        context = _page_context(self.site, self.operation, self.page, self.resource_id)
        return f'{context}: {self.reason}'


class NyaaFormatWarning(UserWarning):
    """
    A change in the response affected one field of an otherwise usable result.

    The client warns when a resource has a valid category code absent from the site's
    enum. Use `warnings.simplefilter <https://docs.python.org/3/library/warnings.html#warnings.simplefilter>`_
    while consuming the iterator to stop on such a change. An unreadable response
    still raises :class:`NyaaParseError`.

    :param site: The client's base URL.
    :type site: str
    :param operation: The operation, ``search`` or ``get_resource``.
    :type operation: str
    :param field: The affected result attribute.
    :type field: str
    :param reason: Why the client could not populate that attribute.
    :type reason: str
    :param page: The search page number, defaults to ``None`` for a detail lookup.
    :type page: int, optional
    :param resource_id: The resource ID if known, defaults to ``None``.
    :type resource_id: int, optional

    :ivar site: The requested site's base URL.
    :vartype site: str
    :ivar operation: The operation that read the response.
    :vartype operation: str
    :ivar field: The affected attribute, such as ``category``.
    :vartype field: str
    :ivar reason: The cause of the missing value.
    :vartype reason: str
    :ivar page: The search page or ``None`` for a detail lookup.
    :vartype page: Optional[int]
    :ivar resource_id: The resource ID or ``None`` when unavailable.
    :vartype resource_id: Optional[int]

    Example::

        >>> from pynyaasi.client import NyaaFormatWarning
        >>> change = NyaaFormatWarning('https://nyaa.si', 'search', 'category', 'Unknown category code', page=2)
        >>> change.field, change.page
        ('category', 2)
    """

    def __init__(self, site: str, operation: str, field: str, reason: str, *, page: Optional[int] = None,
                 resource_id: Optional[int] = None):
        """Retain the field and response identifiers when the warning is raised as an exception."""
        super().__init__(site, operation, field, reason)
        self.site = site
        self.operation = operation
        self.field = field
        self.reason = reason
        self.page = page
        self.resource_id = resource_id

    def __str__(self) -> str:
        """
        Describe the affected field without including search terms or page contents.

        :return: The operation, available identifiers, field and reason.
        :rtype: str
        """
        context = _page_context(self.site, self.operation, self.page, self.resource_id)
        return f'{context} {self.field}: {self.reason}'


def _document(text: str) -> pq:
    """Leave unparseable input to the same page checks as an empty response."""
    try:
        return pq(text, parser='html')
    except (ParserError, ValueError):
        # PyQuery rejects comment-only HTML and decoded text with an XML encoding declaration.
        return pq([])


def _direct_text(elements: pq) -> str:
    """Read decoded text without folding spaces or including text from child elements."""
    return ''.join(text for element in elements for text in element.xpath('text()')).strip()


def _origin(url: SplitResult) -> Tuple[str, Optional[str], Optional[int]]:
    """Identify a search destination by its scheme, host and effective port."""
    port = url.port
    if port is None:
        port = {'http': 80, 'https': 443}.get(url.scheme)
    return url.scheme, url.hostname, port


def _points_to_page(link: pq, number: int) -> bool:
    """Require exactly one page parameter, even when a second one is empty."""
    href = (link.attr('href') or '').partition('#')[0]
    query = href.partition('?')[2]
    return parse_qs(query, keep_blank_values=True).get('p') == [str(number)]


def _earlier_pages_agree(previous: pq, numbers, page: int) -> bool:
    """Check the previous arrow and the increasing sequence of earlier page links."""
    if previous.text().strip() != '«' or previous.parent().has_class('disabled') != (page == 1):
        return False
    if page == 1:
        if previous.attr('href') != '#' or previous.attr('rel'):
            return False
    elif (previous.attr('rel') or '').lower() != 'prev' or not _points_to_page(previous, page - 1):
        return False

    earlier = {str(number): number for number in range(1, page)}
    prior = 0
    gap = False
    for link in numbers:
        label = link.text().strip()
        if label == '…':
            if not link.parent('li.disabled') or link.attr('href') != '#' or not prior or gap:
                return False
            gap = True
            continue
        number = earlier.get(label, 0)
        if number <= prior or (gap and number == prior + 1):
            return False
        if link.parent('li.disabled') or not _points_to_page(link, number):
            return False
        prior = number
        gap = False
    return not gap


def _is_last_category_page(document: pq, page: int) -> bool:
    """Recognise a complete category pager with its disabled next arrow on the requested page."""
    wrapper = document('table.torrent-list').parent('div.table-responsive')
    region = wrapper.next('div.center')
    nav = region.children('nav')
    pager = nav.children('ul.pagination')
    if len(pager) != 1 or len(document('ul.pagination')) != 1:
        return False
    # The document head can advertise a next page even with a disabled arrow.
    if any('next' in element.get('rel').lower().split() for element in document('[rel]')):
        return False
    if len(region.children()) != 1 or len(nav.children()) != 1 or _direct_text(region) or _direct_text(nav):
        return False

    # A page number outside the links would disappear when selecting just the controls.
    controls = pager.children('li')
    if _direct_text(pager) or pager.children(':not(li)') or _direct_text(controls) or controls.children(':not(a)'):
        return False

    # Each control owns one link.
    links = [control.children('a') for control in controls.items()]
    if len(links) < 3 or len(links) != len(region('a')) or any(len(link) != 1 for link in links):
        return False

    previous, *numbers, current, end = links
    if len(pager.children('li.active')) != 1 or not current.parent('li.active:not(.disabled)'):
        return False
    # A screen-reader-only "(current)" span follows the page number.
    if (current.children(':not(span.sr-only)') or _direct_text(current) != str(page)
            or current.attr('href') != '#' or current.attr('rel')):
        return False
    if not end.parent('li.disabled') or end.attr('href') != '#' or end.attr('rel') or end.text().strip() != '»':
        return False
    return _earlier_pages_agree(previous, numbers, page)


def _hex_digest(value: str) -> Optional[str]:
    """Normalise either encoding of a 20-byte info hash for comparison."""
    if re.fullmatch('[A-Za-z2-7]{32}', value):
        return base64.b32decode(value, casefold=True).hex()
    if re.fullmatch('[a-fA-F0-9]{40}', value):
        return value.lower()
    return None


def _magnet_matches(link: Optional[str], digest: str) -> bool:
    """Require a matching BitTorrent info hash in the magnet's exact topics."""
    if not link or not link.lower().startswith('magnet:?'):
        return False
    topics = parse_qs(urlsplit(link).query).get('xt', [])
    prefix = 'urn:btih:'
    hashes = {_hex_digest(topic[len(prefix):]) for topic in topics if topic.lower().startswith(prefix)}
    return hashes == {digest}


def _deprecated_is_batch(item) -> bool:
    """
    Warn that ``is_batch`` is deprecated, and give the value of ``is_hidden``.

    :param item: The item whose ``is_batch`` was read, a :class:`ListItem` or a :class:`ResourceItem`.
    :type item: ListItem or ResourceItem
    :return: ``item.is_hidden``.
    :rtype: bool
    """
    warnings.warn('is_batch is deprecated and will be removed, it never meant "batch release" but "hidden torrent", '
                  'use is_hidden instead.', DeprecationWarning, stacklevel=3)
    return item.is_hidden


@dataclass
class ListItem:
    """
    Read a resource summary from a listing or an exact hash match.

    :meth:`BaseClient.iter_items` yields these records without a separate detail
    request for each row. A normal row uses one status style. A hash redirect
    uses detail-page flags, where hidden and trusted can both be true. All
    fields are constructor arguments, including those that accept ``None``.

    :ivar id: The integer resource ID on this site. IDs are local to the site.
    :vartype id: int
    :ivar category: The site's enum member, or ``None`` for an unfamiliar category code.
    :vartype category: pynyaasi.nyaasi.enum.CategoryType or pynyaasi.sukebei.enum.CategoryType or None
    :ivar category_raw: The original category code on every search result, including hash hits.
        Defaults to ``None`` when omitted during manual construction.
    :vartype category_raw: Optional[str]
    :ivar comments: The number of comments. An ordinary row with no comment link counts as zero.
    :vartype comments: int
    :ivar title: The decoded title, including repeated internal spaces.
    :vartype title: str
    :ivar url: The absolute URL of the detail page.
    :vartype url: str
    :ivar torrent_download_url: The absolute ``.torrent`` URL, or ``None`` for a magnet-only resource.
    :vartype torrent_download_url: Optional[str]
    :ivar magnet_url: The magnet URI from the listing or verified hash redirect.
    :vartype magnet_url: str
    :ivar size_raw: The displayed size and unit. Use :attr:`size` for comparisons and byte conversion.
    :vartype size_raw: str
    :ivar timestamp: The upload instant in Unix seconds. :attr:`datetime` converts it to local time.
    :vartype timestamp: int
    :ivar seeders: The number of peers seeding at the time of the response.
    :vartype seeders: int
    :ivar leechers: The number of peers downloading at the time of the response.
    :vartype leechers: int
    :ivar downloads: The completed download count reported by the site.
    :vartype downloads: int
    :ivar is_trusted: Whether the page marks the uploader as trusted.
    :vartype is_trusted: bool
    :ivar is_remake: Whether the page marks this release as a remake.
    :vartype is_remake: bool
    :ivar is_hidden: Whether the page marks this resource as hidden.
    :vartype is_hidden: bool

    Example::

        >>> from pynyaasi.client import ListItem
        >>> from pynyaasi.nyaasi import CategoryType
        >>> item = ListItem(
        ...     id=1, category=CategoryType.ANIME_RAW, comments=0, title='Demo  clip',
        ...     url='https://nyaa.si/view/1', torrent_download_url=None,
        ...     magnet_url='magnet:?xt=urn:btih:' + '0' * 40,
        ...     size_raw='1.5 KiB', timestamp=1676778484, seeders=2, leechers=0,
        ...     downloads=4, is_trusted=True, is_remake=False, is_hidden=False,
        ... )
        >>> item.title, item.size.bytes, item.torrent_download_url is None
        ('Demo  clip', 1536, True)
        >>> item.datetime.timestamp() == item.timestamp
        True
    """

    id: int
    category: Optional[Enum]
    comments: int
    title: str
    url: str
    torrent_download_url: Optional[str]
    magnet_url: str
    size_raw: str
    timestamp: int
    seeders: int
    leechers: int
    downloads: int
    is_trusted: bool
    is_remake: bool
    #: Whether the site marked this resource as hidden.
    is_hidden: bool
    category_raw: Optional[str] = None

    @property
    def is_batch(self) -> bool:
        """
        Read the deprecated visibility alias and emit a ``DeprecationWarning``.

        Use :attr:`is_hidden` directly. This flag cannot identify a batch release.

        :return: The same value as :attr:`is_hidden`.
        :rtype: bool
        """
        return _deprecated_is_batch(self)

    @property
    def datetime(self):
        """
        Read the upload time in the host's local time zone.

        :return: An aware datetime for the Unix seconds in ``timestamp``.
        :rtype: datetime.datetime
        :raises TypeError: If a manually constructed item has a non-numeric timestamp.
        :raises ValueError: If the timestamp gives an invalid date.
        :raises OverflowError: If the timestamp is outside the supported range.
        :raises OSError: If the platform cannot convert the timestamp.
        :raises KeyError: If the configured local time zone is unknown.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient

            item = next(NyaaSiClient().iter_items('fire force'))
            print(item.datetime.utcoffset())
        """
        return unix_timestamp_to_datetime(self.timestamp)

    @property
    def time(self) -> str:
        """
        Format the upload time as ISO 8601 with its local UTC offset.

        :return: The result of calling ``isoformat()`` on :attr:`datetime`.
        :rtype: str
        :raises TypeError: If a manually constructed item has a non-numeric timestamp.
        :raises ValueError: If the timestamp gives an invalid date.
        :raises OverflowError: If the timestamp is outside the supported range.
        :raises OSError: If the platform cannot convert the timestamp.
        :raises KeyError: If the configured local time zone is unknown.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient

            item = next(NyaaSiClient().iter_items('fire force'))
            print(item.time)
        """
        return self.datetime.isoformat()

    @property
    def size(self) -> SizeProxy:
        """
        Wrap the displayed size without changing the stored label.

        :return: A new proxy for ``size_raw``. Parsing occurs on byte access or comparison.
        :rtype: pynyaasi.client.size.SizeProxy
        """
        return SizeProxy(self.size_raw)


@dataclass
class ResourceItem:
    """
    Read the metadata and optional file list from a resource's detail page.

    :meth:`BaseClient.get_resource` returns this record. The heading marks
    visibility separately from trusted or remake status. Anonymous readers
    normally see only visible resources. All fields are constructor arguments,
    including those that accept ``None``.

    :ivar id: The integer resource ID on this site. IDs are local to the site.
    :vartype id: int
    :ivar category: The site's enum member, or ``None`` for an unfamiliar category code.
    :vartype category: pynyaasi.nyaasi.enum.CategoryType or pynyaasi.sukebei.enum.CategoryType or None
    :ivar category_raw: The original category code on every detail result.
        Defaults to ``None`` when omitted during manual construction.
    :vartype category_raw: Optional[str]
    :ivar title: The heading without surrounding indentation. Internal spaces are preserved.
    :vartype title: str
    :ivar information: The displayed information text, including site placeholders and empty strings.
    :vartype information: str
    :ivar torrent_download_url: The absolute ``.torrent`` URL, or ``None`` for a magnet-only resource.
    :vartype torrent_download_url: Optional[str]
    :ivar magnet_url: The magnet URI, or ``None`` when the detail page omits the link.
    :vartype magnet_url: Optional[str]
    :ivar size_raw: The displayed size and unit. Use :attr:`size` for comparisons and byte conversion.
    :vartype size_raw: str
    :ivar timestamp: The upload instant in Unix seconds. :attr:`datetime` converts it to local time.
    :vartype timestamp: int
    :ivar seeders: The number of peers seeding at the time of the response.
    :vartype seeders: int
    :ivar leechers: The number of peers downloading at the time of the response.
    :vartype leechers: int
    :ivar downloads: The completed download count reported by the site.
    :vartype downloads: int
    :ivar is_trusted: Whether the page marks the uploader as trusted.
    :vartype is_trusted: bool
    :ivar is_remake: Whether the page marks this release as a remake.
    :vartype is_remake: bool
    :ivar is_hidden: Whether the page marks this resource as hidden.
    :vartype is_hidden: bool
    :ivar info_hash: The 40 hexadecimal characters identifying the torrent, as displayed.
    :vartype info_hash: str
    :ivar submitter: The displayed uploader name or anonymous label.
    :vartype submitter: str
    :ivar submitter_url: The absolute uploader profile URL, or ``None`` when the name has no link.
    :vartype submitter_url: Optional[str]
    :ivar description_md: The decoded Markdown with whitespace and literal placeholder text preserved.
        An empty element gives ``''``. A missing element gives ``None``.
    :vartype description_md: Optional[str]
    :ivar directory_tree: The root file or directory. Both an unavailable list and a list too long to
        display give ``None``. Names retain internal spaces without icons or size labels.
    :vartype directory_tree: Optional[pynyaasi.client.directory.DirectoryTreeNode]

    Example::

        >>> from pynyaasi.client import File, ResourceItem
        >>> from pynyaasi.nyaasi import CategoryType
        >>> resource = ResourceItem(
        ...     id=1, category=CategoryType.LITERATURE_ENGLISH, title='Demo',
        ...     information='', torrent_download_url=None,
        ...     magnet_url='magnet:?xt=urn:btih:' + '0' * 40, size_raw='1 Byte',
        ...     timestamp=1676778484, seeders=0, leechers=0, downloads=0,
        ...     is_trusted=False, is_remake=False, is_hidden=False, info_hash='0' * 40,
        ...     submitter='Anonymous', submitter_url=None, description_md='A & B',
        ...     directory_tree=File('readme.txt', '1 Byte'),
        ... )
        >>> tree = resource.directory_tree
        >>> if tree is not None:
        ...     print(tree.name, tree.size.raw)
        readme.txt 1 Byte
        >>> resource.description_md, resource.time == resource.datetime.isoformat()
        ('A & B', True)
    """

    id: int
    category: Optional[Enum]
    title: str
    information: str
    torrent_download_url: Optional[str]
    magnet_url: Optional[str]
    size_raw: str
    timestamp: int
    seeders: int
    leechers: int
    downloads: int
    is_trusted: bool
    is_remake: bool
    #: Whether the site marked this resource as hidden.
    is_hidden: bool
    info_hash: str
    submitter: str
    submitter_url: Optional[str]
    description_md: Optional[str]
    directory_tree: Optional[DirectoryTreeNode]
    category_raw: Optional[str] = None

    @property
    def is_batch(self) -> bool:
        """
        Read the deprecated visibility alias and emit a ``DeprecationWarning``.

        Use :attr:`is_hidden` directly. This flag cannot identify a batch release.

        :return: The same value as :attr:`is_hidden`.
        :rtype: bool
        """
        return _deprecated_is_batch(self)

    @property
    def datetime(self):
        """
        Read the upload time in the host's local time zone.

        :return: An aware datetime for the Unix seconds in ``timestamp``.
        :rtype: datetime.datetime
        :raises TypeError: If a manually constructed item has a non-numeric timestamp.
        :raises ValueError: If the timestamp gives an invalid date.
        :raises OverflowError: If the timestamp is outside the supported range.
        :raises OSError: If the platform cannot convert the timestamp.
        :raises KeyError: If the configured local time zone is unknown.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient

            item = NyaaSiClient().get_resource(1639366)
            print(item.datetime.utcoffset())
        """
        return unix_timestamp_to_datetime(self.timestamp)

    @property
    def time(self) -> str:
        """
        Format the upload time as ISO 8601 with its local UTC offset.

        :return: The result of calling ``isoformat()`` on :attr:`datetime`.
        :rtype: str
        :raises TypeError: If a manually constructed item has a non-numeric timestamp.
        :raises ValueError: If the timestamp gives an invalid date.
        :raises OverflowError: If the timestamp is outside the supported range.
        :raises OSError: If the platform cannot convert the timestamp.
        :raises KeyError: If the configured local time zone is unknown.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient

            item = NyaaSiClient().get_resource(1639366)
            print(item.time)
        """
        return self.datetime.isoformat()

    @property
    def size(self) -> SizeProxy:
        """
        Wrap the displayed size without changing the stored label.

        :return: A new proxy for ``size_raw``. Parsing occurs on byte access or comparison.
        :rtype: pynyaasi.client.size.SizeProxy
        """
        return SizeProxy(self.size_raw)


class BaseClient:
    """
    Share search and detail operations between the two site clients.

    Use :class:`~pynyaasi.nyaasi.client.NyaaSiClient` or
    :class:`~pynyaasi.sukebei.client.SukebeiClient` for the site-specific
    endpoint and enums. Construction does not issue a request.

    :cvar __endpoint__: The site's root URL.
    :cvar __filter_class__: The site's quality filter enum.
    :cvar __default_filter__: The filter to apply when none is supplied.
    :cvar __category_class__: The site's category enum.
    :cvar __default_category__: The category to search by default.
    :ivar timeout: The Requests timeout passed to each lookup.
    :vartype timeout: float or tuple[float, float] or None

    Example::

        >>> from pynyaasi.nyaasi import NyaaSiClient
        >>> from pynyaasi.utils import get_session
        >>> client = NyaaSiClient(timeout=(5, 20))
        >>> client.session is get_session(), client.timeout
        (True, (5, 20))
    """

    __endpoint__: Optional[str] = None
    __filter_class__: Optional[Type[Enum]] = None
    __default_filter__ = None
    __category_class__: Optional[Type[Enum]] = None
    __default_category__ = None

    def __init__(self, session: Optional[requests.Session] = None, timeout=DEFAULT_TIMEOUT):
        """
        Set the session and per-request timeout for a configured site.

        :param session: A caller-owned session for every request, across all threads.
            With the default ``None`` the client resolves the current thread's session
            on demand. The caller controls retries and thread safety for a supplied session.
        :type session: requests.Session, optional
        :param timeout: A timeout in seconds, a ``(connect, read)`` pair, or ``None`` to
            wait indefinitely. Defaults to :data:`pynyaasi.utils.session.DEFAULT_TIMEOUT`.
        :type timeout: float or tuple[float, float] or None, optional
        :raises AssertionError: If the subclass is missing its endpoint, option enums
            or defaults, including direct construction of this base class.
        """
        assert self.__endpoint__ is not None, f'__endpoint__ of {self.__class__.__name__} class not assigned.'
        assert self.__filter_class__ is not None, \
            f'__filter_class__ of {self.__class__.__name__} class not assigned.'
        assert self.__default_filter__ is not None, \
            f'__default_filter__ of {self.__class__.__name__} class not assigned.'
        assert self.__category_class__ is not None, \
            f'__category_class__ of {self.__class__.__name__} class not assigned.'
        assert self.__default_category__ is not None, \
            f'__default_category__ of {self.__class__.__name__} class not assigned.'

        self._session = session
        self.timeout = timeout

    @property
    def session(self) -> requests.Session:
        """
        Return the session the client will use for the next request.

        Without an explicit session, each access calls
        :func:`pynyaasi.utils.session.get_session`. Changes made through
        :func:`pynyaasi.utils.session.configure_http_backend` reach existing
        clients on their next lookup. Errors from a custom factory propagate.

        :return: The supplied session or the session for the current thread.
        :rtype: requests.Session

        Example::

            >>> from requests import Session
            >>> from pynyaasi.nyaasi import NyaaSiClient
            >>> with Session() as session:
            ...     client = NyaaSiClient(session=session)
            ...     client.session is session
            True
        """
        return self._session if self._session is not None else get_session()

    def _view_id(self, url: str) -> Optional[int]:
        """Read a resource ID only from a view on this client's site."""
        target = urlsplit(url)
        site = urlsplit(self.__endpoint__)
        view = re.fullmatch(r'/view/([1-9][0-9]*)', target.path)
        if (target.scheme, target.netloc) != (site.scheme, site.netloc) or not view:
            return None
        return int(view[1])

    def _category_code(self, link: pq, page_url: str) -> str:
        """Read one explicit category parameter on a link back to the site's search page."""
        href = (link.attr('href') or '').partition('#')[0]
        path, _, query = href.partition('?')
        if path != '/':
            # A query-only link on a detail page still points to /view/<id>.
            try:
                reference = urlsplit(path)
                if (reference.scheme or path.startswith('//')) and not reference.netloc:
                    return ''
                target = urlsplit(urljoin(page_url, path))
                if (target.path not in ('', '/') or target.username is not None
                        or _origin(target) != _origin(urlsplit(self.__endpoint__))):
                    return ''
            except ValueError:
                # urlsplit rejects invalid addresses and SplitResult.port rejects invalid ports.
                return ''
        codes = parse_qs(query, keep_blank_values=True).get('c', [])
        return codes[0] if len(codes) == 1 else ''

    def _read_category(self, links: pq, resource_id: int, page: Optional[int], *,
                       detail_url: Optional[str] = None) -> Tuple[Optional[Enum], str]:
        """Resolve a resource's concrete code by value in this site's enum."""
        # The first link on a detail page can be a parent navigation shortcut.
        # Only the concrete child identifies the resource, including for hash filters.
        base = detail_url or self.__endpoint__
        if (detail_url is not None and len(links) == 2
                and re.fullmatch('[1-9][0-9]*_0', self._category_code(links.eq(0), base))):
            links = links.eq(1)
        code = self._category_code(links, base) if len(links) == 1 else ''
        if not re.fullmatch('[1-9][0-9]*_[1-9][0-9]*', code):
            operation = 'get_resource' if page is None else 'search'
            raise NyaaParseError(self.__endpoint__, operation, 'Missing, invalid or ambiguous category',
                                 page=page, resource_id=resource_id)
        return next((member for member in self.__category_class__ if member.value == code), None), code

    def _warn_unknown_category(self, item: Union[ListItem, ResourceItem], page: Optional[int]) -> None:
        """Warn once the complete result is usable, after hash verification and filtering."""
        if item.category is None:
            operation = 'get_resource' if page is None else 'search'
            warnings.warn(NyaaFormatWarning(self.__endpoint__, operation, 'category', 'Unknown category code',
                                            page=page, resource_id=item.id), stacklevel=3)

    # noinspection PyShadowingBuiltins
    def iter_items_by_page(self, query: str = '', filter=..., category=..., sort_by=None, order=Order.DESC,
                           page: int = 1) -> Iterator[ListItem]:
        """
        Yield the rows from one explicit search page in the site's order.

        When iteration starts, the client checks the :ref:`search options <search-options>` before
        sending a request. Each enum option accepts a member, its name or its string
        value. Import the category and filter from the same module as the client.
        An explicit ``sort_by`` also enables ``order``. A recognised empty response
        yields no rows. A malformed row can raise after earlier rows have been yielded.

        An unfamiliar category code emits :class:`NyaaFormatWarning` when you read
        the row. The row keeps ``category_raw`` and has ``category=None``.
        A missing or ambiguous category raises :class:`NyaaParseError`.

        For a complete hexadecimal or Base32 info hash, the client accepts either case and
        ignores surrounding whitespace. Other queries keep their original spelling and spacing.
        On a :ref:`hash redirect <hash-search>`, it verifies the target, displayed hash and
        magnet link before applying the category and filter. Page one yields a single
        :class:`ListItem` if the hit matches those options. Excluded hits and later pages
        with the same verified redirect yield no items.

        This method requests exactly the page you specify. If the page is past the end of
        a category, the site's HTTP error propagates. Use :meth:`iter_items` to follow a
        category to its last page automatically.

        Subclasses that delegate with the same arguments can transform the rows, for
        example with :func:`dataclasses.replace`. The end of a category or a verified
        hash search still applies to the enclosing :meth:`iter_items` call.

        :param query: The search query, defaults to ``''`` (everything).
        :type query: str, optional
        :param filter: The site's filter, defaults to ``NO_FILTER``.
        :type filter: pynyaasi.nyaasi.enum.FilterType or pynyaasi.sukebei.enum.FilterType or str, optional
        :param category: The site's category, defaults to ``ALL_CATEGORIES``.
        :type category: pynyaasi.nyaasi.enum.CategoryType or pynyaasi.sukebei.enum.CategoryType or str, optional
        :param sort_by: The sort key, defaults to ``None`` (the site's own ordering).
        :type sort_by: SortBy or str, optional
        :param order: The sort direction, defaults to ``Order.DESC``. Ignored unless ``sort_by`` is set.
        :type order: Order or str, optional
        :param page: The page to fetch, defaults to ``1``.
        :type page: int, optional
        :return: An iterator of :class:`ListItem` objects.
        :rtype: Iterator[ListItem]
        :raises TypeError: If an option belongs to another enum or has an unsupported type.
        :raises ValueError: If an option string is unknown.
        :raises NyaaFormatWarning: If the caller promotes the category warning to an error.
        :raises NyaaParseError: If the page is unrecognisable or a redirect cannot be verified.
        :raises requests.HTTPError: If the site refuses the page.
        :raises requests.Timeout: If connecting or waiting for response headers times out.
        :raises requests.ConnectionError: If the connection fails or a read stalls during the body.
        :raises requests.RequestException: For other transport failures, such as too many redirects.

        Example::

            >>> from pynyaasi.nyaasi import NyaaSiClient, CategoryType
            >>> from pynyaasi.sukebei import CategoryType as SukebeiCategory
            >>> CategoryType.ANIME_RAW.value == SukebeiCategory.ART_MANGA.value
            True
            >>> rows = NyaaSiClient().iter_items_by_page(category=SukebeiCategory.ART_MANGA)
            >>> next(rows)
            Traceback (most recent call last):
                ...
            TypeError: Expected pynyaasi.nyaasi.enum.CategoryType or a string, got pynyaasi.sukebei.enum.CategoryType.

        To fetch a page, use a category belonging to this client.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient, CategoryType

            client = NyaaSiClient()
            items = list(client.iter_items_by_page('fire force', category=CategoryType.ANIME_RAW))
        """
        # A wrapper can also request an unrelated page before it yields its first row.
        request = _page_request.get()
        if request is not None and (request.client is not self or
                                    request.args != (query, filter, category, sort_by, order, page)):
            request = None

        # The sites recognise uppercase Base32. Leave keywords and their spacing as supplied.
        digest = None
        if isinstance(query, str):
            candidate = query.strip()
            digest = _hex_digest(candidate)
            if digest is not None:
                query = candidate.upper() if len(candidate) == 32 else digest

        params = {
            'f': load_text_from_enum(filter if filter is not ... else self.__default_filter__,
                                     self.__filter_class__),
            'c': load_text_from_enum(category if category is not ... else self.__default_category__,
                                     self.__category_class__),
            'q': query,
        }
        if sort_by is not None:
            params['s'] = load_text_from_enum(sort_by, SortBy)
            params['o'] = load_text_from_enum(order, Order)
        params['p'] = str(page)

        resp = self.session.get(self.__endpoint__, params=params, timeout=self.timeout)

        resp.raise_for_status()
        document = _document(resp.text)
        if resp.history:
            hit = self._parse_hash_redirect(resp.request.url, document, digest, page)
            if page == 1 and self._matches_hash_filters(hit, params['c'], params['f']):
                if request is not None:
                    request.last = True
                self._warn_unknown_category(hit, page)
                yield hit
            return

        for heading in document('h3').items():
            if heading.text().strip() != 'No results found':
                continue
            if document('table tbody tr, a[href*="/view/"]'):
                raise NyaaParseError(self.__endpoint__, 'search', 'Results contradict empty heading', page=page)
            if heading.parent('.container') and not document('table'):
                return

        main_table = document('table.torrent-list')
        headers = main_table('thead tr th')
        body = main_table.children('tbody')
        if len(main_table) != 1 or not headers or len(body) != 1:
            raise NyaaParseError(self.__endpoint__, 'search', 'Missing search results table', page=page)
        if _direct_text(body) or body.children(':not(tr)'):
            raise NyaaParseError(self.__endpoint__, 'search', 'Unexpected content in results table', page=page)

        rows = body.children('tr')
        if not rows and not any(header.text().strip() == 'Name' for header in headers.items()):
            raise NyaaParseError(self.__endpoint__, 'search', 'Unrecognisable empty table', page=page)
        # At the browse cap the sites show the same disabled button. Keep checking the
        # following response for the page-limit message there.
        all_categories = self.__category_class__.__members__.get('ALL_CATEGORIES')
        if (request is not None and query in ('', None) and all_categories is not None
                and params['c'] != all_categories.value and isinstance(page, int) and 1 <= page < 100):
            request.last = _is_last_category_page(document, page)
        for row in rows.items():
            is_trusted = bool(row.has_class('success'))
            is_remake = bool(row.has_class('danger'))
            is_hidden = bool(row.has_class('warning'))
            ta = row('td:nth-child(2) a:nth-last-child(1)')
            title = ta.attr('title')
            url = urljoin(resp.request.url, ta.attr('href'))
            id_ = self._view_id(url)
            if not title or id_ is None:
                raise NyaaParseError(self.__endpoint__, 'search', 'Incomplete result row', page=page)
            category, category_raw = self._read_category(row('td:nth-child(1) a'), id_, page)

            # torrents without a .torrent file have no download link, urljoin(base, None) would return the base url
            torrent_href = row('td:nth-child(3) i.fa-download').parent('a').attr('href')
            torrent_download_url = urljoin(resp.request.url, torrent_href) if torrent_href else None
            magnet_url = row('td:nth-child(3) i.fa-magnet').parent('a').attr('href')

            size_raw = row('td:nth-child(4)').text().strip()
            if not size_raw or not magnet_url:
                raise NyaaParseError(self.__endpoint__, 'search', 'Missing size or magnet link',
                                     page=page, resource_id=id_)
            comment_link = row('td:nth-child(2) a.comments')
            try:
                comments = int(comment_link.text()) if comment_link else 0
                timestamp = int(row('td:nth-child(5)').attr('data-timestamp') or '')
                seeders = int(row('td:nth-child(6)').text())
                leechers = int(row('td:nth-child(7)').text())
                downloads = int(row('td:nth-child(8)').text())
            except ValueError as err:
                # int() rejects a missing or non-numeric date or counter.
                raise NyaaParseError(self.__endpoint__, 'search', 'Invalid date or count',
                                     page=page, resource_id=id_) from err

            item = ListItem(
                id_, category, comments, title, url,
                torrent_download_url, magnet_url,
                size_raw, timestamp, seeders, leechers, downloads,
                is_trusted, is_remake, is_hidden, category_raw=category_raw,
            )
            self._warn_unknown_category(item, page)
            yield item

    def _matches_hash_filters(self, hit: ListItem, category: str, quality: str) -> bool:
        """Apply the search restrictions that the sites bypass when redirecting an info hash."""
        # The parser always supplies a code, even if this version has no enum member for it.
        code = cast(str, hit.category_raw)
        parent = code.partition('_')[0] + '_0'
        if category not in (self.__category_class__.ALL_CATEGORIES.value, parent, code):
            return False
        if quality == self.__filter_class__.TRUSTED_ONLY.value:
            return hit.is_trusted
        if quality == self.__filter_class__.NO_REMAKES.value:
            return not hit.is_remake
        return True

    def _parse_hash_redirect(self, url: str, document: pq, digest: Optional[str], page: int) -> ListItem:
        """Read an exact hash hit from the response that Requests already followed."""
        id_ = self._view_id(url)
        if id_ is None:
            raise NyaaParseError(self.__endpoint__, 'search', 'Unexpected redirect target', page=page)

        resource = self._parse_resource(id_, document, url, search_page=page)
        if digest is None or digest != resource.info_hash.lower():
            raise NyaaParseError(self.__endpoint__, 'search', 'Redirect does not match the requested hash',
                                 page=page, resource_id=id_)
        if not _magnet_matches(resource.magnet_url, digest):
            raise NyaaParseError(self.__endpoint__, 'search', 'Missing or inconsistent magnet link',
                                 page=page, resource_id=id_)

        comments = re.fullmatch(r'Comments\s*-\s*([0-9]+)', document('#comments .panel-title').text().strip())
        if not comments:
            raise NyaaParseError(self.__endpoint__, 'search', 'Missing comment count', page=page, resource_id=id_)
        return ListItem(
            id_, resource.category, int(comments[1]), resource.title, urljoin(url, f'/view/{id_}'),
            resource.torrent_download_url, resource.magnet_url, resource.size_raw, resource.timestamp,
            resource.seeders, resource.leechers, resource.downloads,
            resource.is_trusted, resource.is_remake, resource.is_hidden, category_raw=resource.category_raw,
        )

    # noinspection PyShadowingBuiltins
    def iter_items(self, query: str = '', filter=..., category=..., sort_by=None, order=Order.DESC,
                   from_page: int = 1) -> Iterator[ListItem]:
        """
        Yield each resource ID at most once while following successive pages.

        Results preserve the order in which IDs first appear. New uploads can
        move rows between requests. Deduplication removes repeats but cannot
        recover missed rows. Stop consuming the iterator to avoid later requests.
        As in :meth:`iter_items_by_page`, an unfamiliar category code emits
        :class:`NyaaFormatWarning` and leaves ``category_raw`` available.
        Keep warning filters active while reading the iterator.

        Iteration stops in the following cases
        (see also :ref:`site limits <site-limits>`):

        * A verified :ref:`info hash redirect <hash-search>` ends the search. On page one
          the client yields the hit only if it matches the requested category and filter.
          The client reuses the detail response and never requests a second page.
        * When browsing a specific category without keywords, the site's navigation
          confirms the last page before the 100-page limit. The client yields the
          remaining items on that page without requesting another one. A disabled
          next arrow with conflicting links or page numbers leaves the end uncertain,
          so the client continues to the next page.
        * The site shows a no-match heading or a valid empty results table.
        * A page adds no new torrents. After the 1000-result limit the site repeats the last
          page with HTTP 200.
        * An automatically requested page returns HTTP 403 with the site's page-limit message.
          This happens on page 101 when browsing without a query.

        Other refusals propagate as :class:`requests.HTTPError`, including a refusal of
        the starting page, a 404 on a continuation and an unrelated 403 after earlier results.
        A later request or parse failure leaves earlier results with the caller.

        The :ref:`search options <search-options>` accept the same enum members, names and string values
        as :meth:`iter_items_by_page`. Complete info hashes may use either case and surrounding
        whitespace. Validation runs when iteration starts, before the first request.

        :param query: The search query, defaults to ``''`` (everything).
        :type query: str, optional
        :param filter: The site's filter, defaults to ``NO_FILTER``.
        :type filter: pynyaasi.nyaasi.enum.FilterType or pynyaasi.sukebei.enum.FilterType or str, optional
        :param category: The site's category, defaults to ``ALL_CATEGORIES``.
        :type category: pynyaasi.nyaasi.enum.CategoryType or pynyaasi.sukebei.enum.CategoryType or str, optional
        :param sort_by: The sort key, defaults to ``None`` (the site's own ordering).
        :type sort_by: SortBy or str, optional
        :param order: The sort direction, defaults to ``Order.DESC``. Ignored unless ``sort_by`` is set.
        :type order: Order or str, optional
        :param from_page: The page number to start from, defaults to ``1``.
        :type from_page: int, optional
        :return: An iterator of :class:`ListItem` objects in first-seen order.
        :rtype: Iterator[ListItem]
        :raises TypeError: If an option belongs to another enum or has an unsupported type.
        :raises ValueError: If an option string is unknown.
        :raises NyaaFormatWarning: If the caller promotes the category warning to an error.
        :raises NyaaParseError: If a page is unrecognisable or a redirect cannot be verified.
        :raises requests.HTTPError: If the site refuses a request, other than the 403 which ends the iteration
            as described above.
        :raises requests.Timeout: If connecting or waiting for response headers times out.
        :raises requests.ConnectionError: If the connection fails or a read stalls during the body.
        :raises requests.RequestException: For other transport failures, such as too many redirects.

        Example::

            >>> from pynyaasi.nyaasi import NyaaSiClient
            >>> from pynyaasi.client import Order, SortBy
            >>> results = NyaaSiClient().iter_items('demo', sort_by=SortBy.DATE, order=Order.ASC)
            >>> iter(results) is results
            True

        To resume at a specific page, pass ``from_page`` and consume the results in order.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient

            client = NyaaSiClient()
            for item in client.iter_items('one piece', from_page=13):
                print(item.id, item.title)
        """
        seen = set()
        page = from_page
        while True:
            # The request is sent when the first row is asked for, so this is the only place where the site can
            # refuse the page (raise_for_status). Rows are parsed one by one afterwards and are not guarded.
            request = _PageRequest(self, (query, filter, category, sort_by, order, page))
            token = _page_request.set(request)
            try:
                iterator = self.iter_items_by_page(*request.args)
                first_item = next(iterator)
            except StopIteration:
                break
            except requests.HTTPError as err:
                # raise_for_status() also reports ordinary refusals as 403. Only the site's limit ends a search.
                if (page > from_page and err.response is not None and err.response.status_code == 403
                        and ' '.join(err.response.text.split()) == _PAGE_LIMIT):
                    break
                raise
            finally:
                _page_request.reset(token)

            has_new = False
            for item in chain((first_item,), iterator):
                if item.id not in seen:
                    seen.add(item.id)
                    has_new = True
                    yield item

            if request.last or not has_new:
                break
            page += 1

    def get_resource(self, id_: int) -> ResourceItem:
        """
        Fetch one detail page immediately and return its resource metadata.

        Pass the numeric ID from a listing on this site. A missing description or file list
        is represented by ``None``. A successful response without recognisable resource
        details raises :class:`NyaaParseError`. An unfamiliar category code emits
        :class:`NyaaFormatWarning` and returns the resource with ``category=None``
        and the original code in ``category_raw``.

        :param id_: The ID of the resource.
        :type id_: int
        :return: A :class:`ResourceItem` with resource details.
        :rtype: ResourceItem
        :raises requests.HTTPError: If the site refuses the request or the ID is not found.
        :raises NyaaParseError: If the page is unrecognisable or redirects to a different site or ID.
        :raises NyaaFormatWarning: If the caller promotes the category warning to an error.
        :raises requests.Timeout: If connecting or waiting for response headers times out.
        :raises requests.ConnectionError: If the connection fails or a read stalls during the body.
        :raises requests.RequestException: For other transport failures, such as too many redirects.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient

            resource = NyaaSiClient().get_resource(1639366)
        """
        resp = self.session.get(f'{self.__endpoint__}/view/{id_}', timeout=self.timeout)
        resp.raise_for_status()
        if resp.history and self._view_id(resp.request.url) != id_:
            raise NyaaParseError(self.__endpoint__, 'get_resource', 'Unexpected redirect target', resource_id=id_)
        resource = self._parse_resource(id_, _document(resp.text), resp.request.url)
        self._warn_unknown_category(resource, None)
        return resource

    def _parse_resource(self, id_: int, page: pq, url: str, *, search_page: Optional[int] = None) -> ResourceItem:
        """Read the detail page shared by a direct lookup and a redirected search."""
        def error(reason: str) -> NyaaParseError:
            operation = 'search' if search_page is not None else 'get_resource'
            return NyaaParseError(self.__endpoint__, operation, reason, page=search_page, resource_id=id_)

        panels = list(page('body > .container > .panel').items())
        if len(panels) < 3:
            raise error('Missing resource panels')

        # basic information
        first_block = panels[0]
        is_trusted = first_block.has_class('panel-success')
        is_remake = first_block.has_class('panel-danger')
        # the panel has no warning style, a hidden torrent only gets a dark gray heading
        is_hidden = 'darkgray' in (first_block('.panel-heading').attr('style') or '').replace(' ', '').lower()
        title = _direct_text(first_block('.panel-heading .panel-title'))
        if not title:
            raise error('Missing resource title')

        torrent_download_url = None
        magnet_url = None
        for aitem in first_block('.panel-footer > a').items():
            # the footer has these two links and nothing else
            if 'magnet' in aitem.text().strip().lower():
                magnet_url = aitem.attr('href')
            else:
                torrent_download_url = urljoin(url, aitem.attr('href'))

        # header arguments
        arguments = {}
        for row in first_block('.panel-body .row').items():
            labels = list(row('.col-md-1').items())
            contents = list(row('.col-md-5').items())
            if len(labels) != len(contents):
                raise error('Unpaired resource labels and values')

            for label, content in zip(labels, contents):
                label_text = re.sub(r'[\W_]+', '_', label.text().lower()).strip('_')
                content_text = content.text().strip()
                if label_text == 'category':
                    if label_text in arguments:
                        raise error('Duplicate resource category')
                    arguments[label_text] = self._read_category(content('a'), id_, search_page, detail_url=url)
                elif label_text in {'date', 'seeders', 'leechers', 'completed'}:
                    key = {'date': 'timestamp', 'completed': 'downloads'}.get(label_text, label_text)
                    value = content.attr('data-timestamp') if label_text == 'date' else content_text
                    try:
                        arguments[key] = int(value or '')
                    except ValueError as err:
                        # int() rejects a missing or non-numeric date or counter.
                        raise error('Invalid date or count') from err
                elif label_text == 'submitter':
                    if list(content('a').items()):
                        arguments['submitter'] = content('a').text().strip()
                        arguments['submitter_url'] = urljoin(url, content('a').attr('href'))
                    else:
                        arguments['submitter'] = content.text().strip()
                        arguments['submitter_url'] = None
                elif label_text == 'file_size':
                    arguments['size_raw'] = content_text
                else:
                    arguments[label_text] = content_text

        fields = {'category', 'timestamp', 'submitter', 'submitter_url', 'seeders', 'leechers', 'downloads',
                  'size_raw', 'information', 'info_hash'}
        if (arguments.keys() != fields or not arguments['size_raw']
                or not re.fullmatch('[a-fA-F0-9]{40}', arguments['info_hash'])):
            raise error('Incomplete or unrecognisable resource details')

        # description
        # The site escapes the markdown source and the browser renders the text content of the div. Serializing the
        # inner html would escape & < > again, and PyQuery.text() would squash the line breaks, so take the text
        # content which lxml decoded.
        description_el = page('#torrent-description')
        description_md = ''.join(description_el[0].itertext()) if len(description_el) else None

        # folder tree
        third_block = panels[2]
        list_header = third_block('.panel-body > ul > li')

        def _recursive_extraction(element):
            if list(element.children('a.folder')):
                _folder_name = _direct_text(element.children('a.folder'))
                items = element.children('ul').children('li')
                return Directory(_folder_name, [_recursive_extraction(item) for item in items.items()])

            elif list(element.children('i.fa-file')):
                _file_raw_size = element('.file-size').text().strip().strip('(').strip(')').strip()
                _file_name = _direct_text(element)
                if not _file_name or not _file_raw_size:
                    raise error('Missing file name or size')
                return File(_file_name, _file_raw_size)

            else:
                raise error('Unknown entry in file list')

        if list_header:
            file_node = _recursive_extraction(list_header)
        else:
            file_node = None
        category, category_raw = arguments.pop('category')
        return ResourceItem(
            id=id_, title=title,
            category=category, category_raw=category_raw,
            torrent_download_url=torrent_download_url,
            magnet_url=magnet_url,
            is_trusted=is_trusted,
            is_hidden=is_hidden,
            is_remake=is_remake,
            description_md=description_md,
            directory_tree=file_node,
            **arguments
        )
