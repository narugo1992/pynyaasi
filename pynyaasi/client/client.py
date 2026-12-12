import base64
import re
import warnings
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Type, Any, Iterator
from urllib.parse import urljoin

import requests
from hbutils.system import urlsplit
from lxml.etree import ParserError
from pyquery import PyQuery as pq

from .directory import DirectoryTreeNode, Directory, File
from .enum import SortBy, Order
from .size import SizeProxy
from ..utils import load_text_from_enum, get_session, unix_timestamp_to_datetime, load_from_enum, DEFAULT_TIMEOUT

# A verified redirect is the entire search. A normal one-row page can still have a successor.
_END_OF_SEARCH = object()
_PAGE_LIMIT = "You've exceeded the maximum number of pages. Please make your search query less broad."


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
        context = [site, operation]
        if page is not None:
            context.append(f'page {page}')
        if resource_id is not None:
            context.append(f'resource {resource_id}')
        super().__init__(f'{" ".join(context)}: {reason}')


def _document(text: str) -> pq:
    """Leave unparseable input to the same page checks as an empty response."""
    try:
        return pq(text, parser='html')
    except (ParserError, ValueError):
        # PyQuery rejects comment-only HTML and decoded text with an XML encoding declaration.
        return pq([])


def _name_text(elements: pq) -> str:
    """Keep decoded name text and its spaces, excluding child icons, sizes and nested lists."""
    return ''.join(text for element in elements for text in element.xpath('text()')).strip()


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
    A torrent as it is shown in a list of the site, i.e. in a search or in a category.

    :ivar title: The title with its internal whitespace preserved, including on exact hash matches.
    :vartype title: str
    :ivar torrent_download_url: Url of the ``.torrent`` file, ``None`` for a torrent which has no such file and is
        only shared by its magnet link.
    :vartype torrent_download_url: Optional[str]
    :ivar is_trusted: Whether the uploader is trusted.
    :vartype is_trusted: bool
    :ivar is_remake: Whether the torrent is a remake.
    :vartype is_remake: bool
    :ivar is_hidden: Whether the torrent is hidden. The site only shows hidden torrents to their uploader and to
        the moderators, so an anonymous client does not get ``True`` here.
    :vartype is_hidden: bool
    """
    id: int
    category: Any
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
    is_hidden: bool

    @property
    def is_batch(self) -> bool:
        """
        Deprecated alias of :attr:`is_hidden`, it never meant "batch": nyaa has no such thing.

        :return: The same value as :attr:`is_hidden`.
        :rtype: bool
        """
        return _deprecated_is_batch(self)

    @property
    def datetime(self):
        """
        Get the datetime of the item's timestamp.

        :return: The datetime of the item.
        :rtype: datetime.datetime
        """
        return unix_timestamp_to_datetime(self.timestamp)

    @property
    def time(self) -> str:
        """
        Get the timestamp of the item in ISO format.

        :return: The timestamp of the item in ISO format.
        :rtype: str
        """
        return self.datetime.isoformat()

    @property
    def size(self) -> SizeProxy:
        """
        Get the size of the item as a SizeProxy object.

        :return: The size of the item.
        :rtype: SizeProxy
        """
        return SizeProxy(self.size_raw)


@dataclass
class ResourceItem:
    """
    A torrent as it is shown on its own page.

    :ivar title: The decoded heading without surrounding indentation. Internal spaces are preserved.
    :vartype title: str
    :ivar directory_tree: The file tree, or ``None`` when unavailable. File and directory names keep
        internal whitespace and exclude icons and size labels.
    :vartype directory_tree: Optional[DirectoryTreeNode]
    :ivar torrent_download_url: Url of the ``.torrent`` file, ``None`` for a torrent which has no such file and is
        only shared by its magnet link.
    :vartype torrent_download_url: Optional[str]
    :ivar is_hidden: Whether the torrent is hidden, see :attr:`ListItem.is_hidden`.
    :vartype is_hidden: bool
    :ivar description_md: The description of the torrent in Markdown, exactly as the uploader wrote it (``&``, ``<``
        and ``>`` are not escaped), ``None`` if the page has no description element.
    :vartype description_md: Optional[str]
    """
    id: int
    category: Any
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
    is_hidden: bool
    info_hash: str
    submitter: str
    submitter_url: Optional[str]
    description_md: Optional[str]
    directory_tree: Optional[DirectoryTreeNode]

    @property
    def is_batch(self) -> bool:
        """
        Deprecated alias of :attr:`is_hidden`, it never meant "batch": nyaa has no such thing.

        :return: The same value as :attr:`is_hidden`.
        :rtype: bool
        """
        return _deprecated_is_batch(self)

    @property
    def datetime(self):
        """
        Get the datetime of the item's timestamp.

        :return: The datetime of the item.
        :rtype: datetime.datetime
        """
        return unix_timestamp_to_datetime(self.timestamp)

    @property
    def time(self) -> str:
        """
        Get the timestamp of the item in ISO format.

        :return: The timestamp of the item in ISO format.
        :rtype: str
        """
        return self.datetime.isoformat()

    @property
    def size(self) -> SizeProxy:
        """
        Get the size of the item as a SizeProxy object.

        :return: The size of the item.
        :rtype: SizeProxy
        """
        return SizeProxy(self.size_raw)


class BaseClient:
    """
    A base class for clients that interact with websites like nyaa.si.

    Attributes:
        - __endpoint__: The base URL for the website.
        - __filter_class__: The class that defines filtering options.
        - __default_filter__: The default filtering option.
        - __category_class__: The class that defines item categories.
        - __default_category__: The default item category.

    Methods:
        - iter_items_by_page: Iterates through items on the website by page.
        - iter_items: Iterates through items on the website with paging support.
        - get_resource: Retrieves detailed information about a resource.
    """

    __endpoint__: Optional[str] = None
    __filter_class__: Optional[Type[Enum]] = None
    __default_filter__ = None
    __category_class__: Optional[Type[Enum]] = None
    __default_category__ = None

    def __init__(self, session: Optional[requests.Session] = None, timeout=DEFAULT_TIMEOUT):
        """
        Initialize the BaseClient.

        :param session: The session which sends every request of this client, from every thread, defaults to
            ``None``: each request then goes through the session of the current thread, see
            :func:`pynyaasi.utils.session.get_session`, which retries refusals that may pass. A given session is used as it
            is, it is not made thread-safe or given retries.
        :type session: requests.Session, optional
        :param timeout: The ``timeout`` of every request, as in :mod:`requests`: seconds, or a tuple
            ``(connect, read)``, or ``None`` to wait forever. Defaults to :data:`pynyaasi.utils.session.DEFAULT_TIMEOUT`.
        :type timeout: float or Tuple[float, float] or None, optional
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
        The session which sends the next request of the current thread.

        It is the session given to the constructor, or else the session of the current thread
        (:func:`pynyaasi.utils.session.get_session`), looked up on every request: a client may be shared by threads, and
        :func:`pynyaasi.utils.session.configure_http_backend` takes effect on existing clients too.

        :return: The session.
        :rtype: requests.Session
        """
        return self._session if self._session is not None else get_session()

    # noinspection PyShadowingBuiltins
    def iter_items_by_page(self, query: str = '', filter=..., category=..., sort_by=None, order=Order.DESC,
                           page: int = 1) -> Iterator[ListItem]:
        """
        Iterate over one page of search results.

        When iteration starts, the client checks the :ref:`search options <search-options>` before
        sending a request. Each option accepts a member of the expected enum, its name or its string
        value. Import the category and filter from the same module as the client.

        If the site redirects an exact info hash to its matching resource, page one yields
        one :class:`ListItem`. A later page with the same redirect is empty.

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
        :raises ValueError: If an option string is unknown or the response contains an unknown category.
        :raises NyaaParseError: If the page is unrecognisable or a redirect cannot be verified.
        :raises requests.HTTPError: If the site refuses the page.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient, CategoryType

            client = NyaaSiClient()
            items = list(client.iter_items_by_page('fire force', category=CategoryType.ANIME_RAW))
        """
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
            hit = self._parse_hash_redirect(resp.request.url, document, query, page)
            if page == 1:
                yield hit
            return _END_OF_SEARCH

        main_table = document('table.torrent-list')
        if not main_table and document('body > .container > h3').text() == 'No results found':
            return
        body = main_table.children('tbody')
        if len(main_table) != 1 or not main_table('thead tr th') or len(body) != 1:
            raise NyaaParseError(self.__endpoint__, 'search', 'Missing search results table', page=page)

        for row in body.children('tr').items():
            is_trusted = bool(row.has_class('success'))
            is_remake = bool(row.has_class('danger'))
            is_hidden = bool(row.has_class('warning'))
            category_raw = urlsplit(row('td:nth-child(1) a').attr('href') or '').query_dict.get('c')
            ta = row('td:nth-child(2) a:nth-last-child(1)')
            title = ta.attr('title')
            url = urljoin(resp.request.url, ta.attr('href'))
            view = re.fullmatch(r'/view/([1-9][0-9]*)', urlsplit(url).path)
            if not category_raw or not title or not view:
                raise NyaaParseError(self.__endpoint__, 'search', 'Incomplete result row', page=page)
            id_ = int(view[1])
            category = load_from_enum(category_raw, self.__category_class__)

            # torrents without a .torrent file have no download link, urljoin(base, None) would return the base url
            torrent_href = row('td:nth-child(3) i.fa-download').parent('a').attr('href')
            torrent_download_url = urljoin(resp.request.url, torrent_href) if torrent_href else None
            magnet_url = row('td:nth-child(3) i.fa-magnet').parent('a').attr('href')

            size_raw = row('td:nth-child(4)').text().strip()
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

            yield ListItem(
                id_, category, comments, title, url,
                torrent_download_url, magnet_url,
                size_raw, timestamp, seeders, leechers, downloads,
                is_trusted, is_remake, is_hidden,
            )

    def _parse_hash_redirect(self, url: str, document: pq, query: str, page: int) -> ListItem:
        """Read an exact hash hit from the response that Requests already followed."""
        target = urlsplit(url)
        site = urlsplit(self.__endpoint__)
        view = re.fullmatch(r'/view/([1-9][0-9]*)', target.path)
        if (target.scheme, target.host) != (site.scheme, site.host) or not view:
            raise NyaaParseError(self.__endpoint__, 'search', 'Unexpected redirect target', page=page)

        id_ = int(view[1])
        resource = self._parse_resource(id_, document, url, search_page=page)
        if re.fullmatch('[A-Za-z2-7]{32}', query):
            query = base64.b32decode(query, casefold=True).hex()
        if not re.fullmatch('[a-fA-F0-9]{40}', query) or query.lower() != resource.info_hash.lower():
            raise NyaaParseError(self.__endpoint__, 'search', 'Redirect does not match the requested hash',
                                 page=page, resource_id=id_)

        comments = re.fullmatch(r'Comments\s*-\s*([0-9]+)', document('#comments .panel-title').text().strip())
        if not comments:
            raise NyaaParseError(self.__endpoint__, 'search', 'Missing comment count', page=page, resource_id=id_)
        return ListItem(
            id_, resource.category, int(comments[1]), resource.title, urljoin(url, target.path),
            resource.torrent_download_url, resource.magnet_url, resource.size_raw, resource.timestamp,
            resource.seeders, resource.leechers, resource.downloads,
            resource.is_trusted, resource.is_remake, resource.is_hidden,
        )

    # noinspection PyShadowingBuiltins
    def iter_items(self, query: str = '', filter=..., category=..., sort_by=None, order=Order.DESC,
                   from_page: int = 1):
        """
        Iterates through items on the website with paging support.

        Every torrent is yielded once. Iteration stops in the following cases
        (see also :ref:`site limits <site-limits>`):

        * a verified :ref:`info hash redirect <hash-search>` supplies the only hit on page one.
          The client reuses the detail response and never requests a second page;
        * a page without any row, this is the end of a search which has less than 1000 results;
        * a page which brings no new torrent. A search is cut off at 1000 results, after that the site
          keeps answering with the last page (HTTP 200) instead of an empty one;
        * an automatically requested page returns HTTP 403 with the site's page-limit message.
          This happens on page 101 when browsing without a query.

        Other refusals propagate as :class:`requests.HTTPError`, including a refusal of
        the starting page and an unrelated 403 after earlier results.

        The :ref:`search options <search-options>` accept the same enum members, names and string values
        as :meth:`iter_items_by_page`. Validation runs when iteration starts, before the first request.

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
        :return: An iterator of :class:`ListItem` objects, each torrent once.
        :rtype: Iterator[ListItem]
        :raises TypeError: If an option belongs to another enum or has an unsupported type.
        :raises ValueError: If an option string is unknown or the response contains an unknown category.
        :raises NyaaParseError: If a page is unrecognisable or a redirect cannot be verified.
        :raises requests.HTTPError: If the site refuses a request, other than the 403 which ends the iteration
            as described above.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient

            client = NyaaSiClient()
            # at most 1000 results, the site does not serve more for one search
            items = list(client.iter_items('one piece'))

        """
        seen = set()
        page = from_page
        while True:
            iterator = self.iter_items_by_page(query, filter, category, sort_by, order, page)

            # The request is sent when the first row is asked for, so this is the only place where the site can
            # refuse the page (raise_for_status). Rows are parsed one by one afterwards and are not guarded.
            try:
                item = next(iterator)
            except StopIteration:
                break
            except requests.HTTPError as err:
                # raise_for_status() also reports ordinary refusals as 403. Only the site's limit ends a search.
                if (page > from_page and err.response is not None and err.response.status_code == 403
                        and ' '.join(err.response.text.split()) == _PAGE_LIMIT):
                    break
                raise

            has_new = False
            while True:
                if item.id not in seen:
                    seen.add(item.id)
                    has_new = True
                    yield item

                try:
                    item = next(iterator)
                except StopIteration as end:
                    if end.value is _END_OF_SEARCH or not has_new:
                        return
                    break
            page += 1

    def get_resource(self, id_: int):
        """
        Retrieve a resource from its detail page.

        A missing description or file list is represented by ``None``. A successful response
        without recognisable resource details raises :class:`NyaaParseError`.

        :param id_: The ID of the resource.
        :type id_: int
        :return: A :class:`ResourceItem` with resource details.
        :rtype: ResourceItem
        :raises requests.HTTPError: If the site refuses the request or the ID is not found.
        :raises NyaaParseError: If the detail page is missing or malformed.
        :raises ValueError: If the page contains an unknown category.

        .. code-block:: python

            from pynyaasi.nyaasi import NyaaSiClient

            resource = NyaaSiClient().get_resource(1639366)
        """
        resp = self.session.get(f'{self.__endpoint__}/view/{id_}', timeout=self.timeout)
        resp.raise_for_status()
        return self._parse_resource(id_, _document(resp.text), resp.request.url)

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
        title = _name_text(first_block('.panel-heading .panel-title'))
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
                    category_raw = urlsplit(content('a:nth-last-child(1)').attr('href') or '').query_dict.get('c')
                    if not category_raw:
                        raise error('Missing resource category')
                    arguments[label_text] = load_from_enum(category_raw, self.__category_class__)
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
        if arguments.keys() != fields or not re.fullmatch('[a-fA-F0-9]{40}', arguments['info_hash']):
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
                _folder_name = _name_text(element.children('a.folder'))
                items = element.children('ul').children('li')
                return Directory(_folder_name, [_recursive_extraction(item) for item in items.items()])

            elif list(element.children('i.fa-file')):
                _file_raw_size = element('.file-size').text().strip().strip('(').strip(')').strip()
                return File(_name_text(element), _file_raw_size)

            else:
                raise error('Unknown entry in file list')

        if list_header:
            file_node = _recursive_extraction(list_header)
        else:
            file_node = None
        return ResourceItem(
            id=id_, title=title,
            torrent_download_url=torrent_download_url,
            magnet_url=magnet_url,
            is_trusted=is_trusted,
            is_hidden=is_hidden,
            is_remake=is_remake,
            description_md=description_md,
            directory_tree=file_node,
            **arguments
        )
