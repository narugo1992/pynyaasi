"""Search either site and read resource details through a shared HTTP client.

:class:`BaseClient` implements lazy listings and individual lookups. Each site supplies
its own endpoint and enums. A listing yields :class:`ListItem` objects, while a detail
request returns a :class:`ResourceItem`.
"""

import base64
import datetime as dt
import re
import sys
import warnings
from contextvars import ContextVar
from dataclasses import dataclass, fields
from enum import Enum
from ipaddress import ip_address
from itertools import chain
from typing import TYPE_CHECKING, Dict, Iterator, Literal, Optional, Tuple, Type, Union, cast
from urllib.parse import SplitResult, parse_qs, urljoin, urlsplit

import requests
from lxml.etree import ParserError
from pyquery import PyQuery as pq

from .directory import DirectoryTreeNode, Directory, File
from .enum import SortBy, Order
from .size import SizeProxy
from ..utils import load_text_from_enum, get_session, unix_timestamp_to_datetime, DEFAULT_TIMEOUT
from ..utils.session import _Timeout

# Before 3.10 only the builtins stubs name the type of Ellipsis.
if sys.version_info >= (3, 10):
    from types import EllipsisType as ellipsis

# The two sites' filter and category enums are string subclasses.
if TYPE_CHECKING or sys.version_info >= (3, 10):
    _SiteOption = Union[str, ellipsis]
else:
    _SiteOption = Union[str, type(Ellipsis)]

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

    A missing counter, unknown category code or omitted Information pair leaves
    the affected field at ``None``. An additional, well-paired detail label is
    ignored with a warning identifying the label. No extra attribute is created.
    Detail warnings also apply to a verified hash hit after filtering.
    Use `warnings.simplefilter <https://docs.python.org/3/library/warnings.html#warnings.simplefilter>`_
    while consuming the iterator to stop on such a change. An unreadable response
    still raises :class:`NyaaParseError`.

    :param site: The client's base URL.
    :type site: str
    :param operation: The operation, ``search`` or ``get_resource``.
    :type operation: str
    :param field: The affected result attribute or normalised extra label.
    :type field: str
    :param reason: Why a field was omitted or ignored.
    :type reason: str
    :param page: The search page number, defaults to ``None`` for a detail lookup.
    :type page: int, optional
    :param resource_id: The resource ID if known, defaults to ``None``.
    :type resource_id: int, optional

    :ivar site: The requested site's base URL.
    :vartype site: str
    :ivar operation: The operation that read the response.
    :vartype operation: str
    :ivar field: The affected attribute or normalised extra label, such as ``views``.
    :vartype field: str
    :ivar reason: The reason for the warning.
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
        Describe the affected field without including search terms or field values.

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


_STATISTICS = ('seeders', 'leechers', 'downloads')
_COUNTERS = (*_STATISTICS, 'comments')
_COUNTER_ICONS = {
    'fa-comments-o': 'comments', 'fa-arrow-up': 'seeders', 'fa-arrow-down': 'leechers', 'fa-check': 'downloads',
}
_RESOURCE_FIELDS = {
    'category': 'category', 'date': 'timestamp', 'submitter': 'submitter', 'information': 'information',
    'seeders': 'seeders', 'leechers': 'leechers', 'completed': 'downloads',
    'file_size': 'size_raw', 'info_hash': 'info_hash',
}
_FileListReason = Literal['unavailable', 'too_many_files']
_FILE_MESSAGES: Dict[str, _FileListReason] = {
    'File list is not available for this torrent.': 'unavailable',
    'Too many files to display.': 'too_many_files',
}
_FILE_HEADINGS = ('File list', *_FILE_MESSAGES)


def _resource_label(label: pq) -> str:
    """Use the same field spelling when locating and reading metadata."""
    return re.sub(r'[\W_]+', '_', label.text().lower()).strip('_')


def _resource_panels(page: pq):
    """Find independent sections. A notice may have its own heading, rows, links or lists."""
    metadata, files = [], []
    panels = page('body > .container > .panel:not(#comments)')
    for panel in panels.items():
        body = panel.children('.panel-body')
        labels = body.children('.row').children('.col-md-1')
        if {'category', 'info_hash'} <= {_resource_label(label) for label in labels.items()}:
            metadata.append(panel)
        elif (body.has_class('torrent-file-list')
              or panel.children('.panel-heading').children('.panel-title').text().strip() in _FILE_HEADINGS):
            files.append(panel)
    return metadata, panels.children('#torrent-description'), files


def _is_hidden(element) -> bool:
    """Check visibility on the element itself, allowing folders to collapse their child list."""
    style = element.get('style', '')
    return (element.tag in {'script', 'style', 'template', 'noscript'} or 'hidden' in element.attrib
            or 'hidden' in element.get('class', '').split()
            or bool(style and re.search(r'(display\s*:\s*none|visibility\s*:\s*hidden)', style, re.I)))


def _has_hidden_content(node) -> bool:
    """Reject invisible text that would change a field read with text_content or itertext."""
    return any(_is_hidden(element) for element in node.iter('*'))


def _field_text(node) -> str:
    """Keep separate runs of digits from joining into a different number or digest."""
    return ' '.join(part.strip() for part in node.itertext() if part.strip())


def _check_size(text: str) -> None:
    """Check that the label includes a unit and is usable before returning the resource."""
    match = re.fullmatch(r'([0-9]+(?:\.[0-9]+)?)\s+([a-zA-Z]+)', text)
    # The size converter rounds a fractional byte. A displayed byte count must be exact.
    if not match or (match[2].lower() in {'byte', 'bytes', 'b'} and match[1].partition('.')[2].strip('0')):
        raise ValueError('Malformed size label')
    int(SizeProxy(text))


def _file_entries(listing) -> Iterator[DirectoryTreeNode]:
    """Read every entry in order, allowing comments but no stray text between them."""
    if (listing.text or '').strip():
        raise ValueError('Unexpected text before file list entries')
    for node in listing:
        if (node.tail or '').strip():
            raise ValueError('Unexpected text after file list entry')
        if isinstance(node.tag, str):
            yield _file_entry(node)


def _file_entry(node) -> DirectoryTreeNode:
    """Verify the name and structure of a file or folder before adding it to its parent."""
    if (node.tag != 'li' or _is_hidden(node) or len(node) != 2 or (node.text or '').strip()
            or (node[1].tail or '').strip()):
        raise ValueError('Malformed file list entry')
    marker, value = node
    classes = marker.get('class', '').split()
    if marker.tag == 'a' and 'folder' in classes:
        name = (marker.text or '').strip()
        if len(marker):
            icon = marker[0]
            if (name or len(marker) != 1 or icon.tag != 'i' or len(icon)
                    or (icon.text or '').strip() or 'fa-file' in icon.get('class', '').split()):
                raise ValueError('Ambiguous folder name or icon')
            name = (icon.tail or '').strip()
        if not name or _is_hidden(marker) or value.tag != 'ul' or (marker.tail or '').strip():
            raise ValueError('Malformed folder')
        return Directory(name, list(_file_entries(value)))

    name = (marker.tail or '').strip()
    size = (value.text or '').strip()
    if (marker.tag != 'i' or 'fa-file' not in classes or len(marker) or (marker.text or '').strip() or not name
            or 'fa-folder' in classes or 'fa-folder-open' in classes
            or value.tag != 'span' or 'file-size' not in value.get('class', '').split() or len(value)
            or _is_hidden(value) or not size.startswith('(') or not size.endswith(')')):
        raise ValueError('Malformed file')
    raw = size[1:-1].strip()
    _check_size(raw)
    return File(name, raw)


def _file_list(panel: pq) -> Tuple[Optional[DirectoryTreeNode], Optional[_FileListReason]]:
    """Only explicit site messages explain an absent list. A present list has one root."""
    heading = panel.children('.panel-heading')
    title = heading.children('.panel-title')
    if (len(heading) != 1 or len(title) != 1 or _direct_text(panel)
            or len(heading.children()) != 1 or _direct_text(heading) or _has_hidden_content(heading[0])):
        raise ValueError('Missing or ambiguous file heading')
    text = title.text().strip()
    if text in _FILE_MESSAGES:
        if len(panel.children()) != 1:
            raise ValueError('Conflicting file list and absence message')
        return None, _FILE_MESSAGES[text]

    body = panel.children('.panel-body.torrent-file-list')
    roots = body.children('ul')
    if (text != 'File list' or len(panel.children()) != 2 or len(body) != 1 or _direct_text(body)
            or len(body.children()) != 1 or len(roots) != 1):
        raise ValueError('Missing or ambiguous file list')
    root, = _file_entries(roots[0])  # An empty list or competing roots raise ValueError.
    return root, None


def _decimal(text: str) -> int:
    """Dates and available counters use unsigned decimal digits."""
    if not re.fullmatch('[0-9]+', text):
        raise ValueError('Expected decimal digits')
    return int(text)


def _count(cell: pq, *, heading: bool = False) -> Optional[int]:
    """Read one counter without concatenating adjacent numbers across tags."""
    if len(cell) != 1:
        raise ValueError('Expected one counter')
    if _has_hidden_content(cell[0]):
        raise ValueError('Hidden counter content')
    text = _field_text(cell[0])
    if heading:
        match = re.fullmatch(r'Comments\s*-\s*(.+)', text)
        if not match:
            raise ValueError('Missing comment count')
        text = match[1]
    return None if text in ('-', 'Coming soon') else _decimal(text)


def _listing_columns(table: pq, site: str, page: int) -> Tuple[str, ...]:
    """Resolve the logical header to physical cells once for a nonempty listing."""
    head = table.children('thead')
    row = head.children('tr')
    if len(head) != 1 or len(row) != 1 or len(head.children()) != 1 or _direct_text(row):
        raise NyaaParseError(site, 'search', 'Invalid results header', page=page)

    names = []
    for cell in row.children():
        classes = [c[4:] for c in cell.get('class', '').split() if c.startswith('hdr-')]
        if (cell.tag != 'th' or cell.get('colspan', '1') != '1' or cell.get('rowspan', '1') != '1'
                or len(classes) != 1 or not classes[0] or classes[0] in names):
            raise NyaaParseError(site, 'search', 'Ambiguous results column', page=page)
        name, = classes
        # The header class, labels, known counter icons and sorting links must agree.
        labels = cell.xpath('.//@title | .//@aria-label')
        labels.append(''.join(cell.itertext()))
        for icon in cell.xpath('.//i/@class'):
            labels.extend(_COUNTER_ICONS[c] for c in icon.split() if c in _COUNTER_ICONS)
        for label in labels:
            label = label.strip().lower()
            if label == 'completed downloads':
                label = 'downloads'
            if label and (label in _COUNTERS or name in _COUNTERS) and label != name:
                raise NyaaParseError(site, 'search', 'Conflicting column label', page=page)
        sorts = [key for href in cell.xpath('.//a/@href')
                 for key in parse_qs(href.partition('#')[0].partition('?')[2], keep_blank_values=True).get('s', [])]
        if sorts and sorts != ['id' if name == 'date' else name]:
            raise NyaaParseError(site, 'search', 'Conflicting results header', page=page)
        names.append(name)

    required = {'category', 'name', 'comments', 'link', 'size', 'date'}
    if not required.issubset(names) or names.index('comments') != names.index('name') + 1:
        raise NyaaParseError(site, 'search', 'Incomplete results header', page=page)
    # A comment link, when present, sits inside the two-column title cell.
    names.remove('comments')
    return tuple(names)


def _listing_cells(row: pq, columns: Tuple[str, ...], site: str, page: int) -> Dict[str, pq]:
    """Match a complete row to the header before reading any of its values."""
    cells = row.children()
    if (len(cells) != len(columns) or _direct_text(row)
            or any(cell.tag != 'td' or cell.get('rowspan', '1') != '1'
                   or cell.get('colspan', '1') != ('2' if name == 'name' else '1')
                   for name, cell in zip(columns, cells))):
        raise NyaaParseError(site, 'search', 'Result row does not match header', page=page)
    return dict(zip(columns, cells.items()))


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


def _magnet_matches(link: str, digest: Optional[str]) -> bool:
    """Require a matching BitTorrent info hash in the magnet's exact topics."""
    if not link.lower().startswith('magnet:?'):
        return False
    if digest is None:  # Ordinary rows have no independent info hash.
        return True
    topics = parse_qs(urlsplit(link).query).get('xt', [])
    prefix = 'urn:btih:'
    hashes = {_hex_digest(topic[len(prefix):]) for topic in topics if topic.lower().startswith(prefix)}
    return hashes == {digest}


def _link_path(href: str, url: str) -> Tuple[str, bool]:
    """Resolve the route before deciding its role. Only plain same-origin paths identify resources."""
    try:
        reference = urlsplit(href)
        target = urlsplit(urljoin(url, href))
        has_authority = bool(reference.netloc) or not (reference.scheme or href.startswith('//'))
        local = (has_authority and target.username is None and _origin(target) == _origin(urlsplit(url))
                 and not target.query and not target.fragment)
    except ValueError as err:
        # urlsplit rejects malformed hosts and SplitResult.port rejects invalid ports.
        raise ValueError('Malformed resource link') from err
    return target.path, local


def _address_annotation(text: str) -> bool:
    """Validate the optional address without forwarding its value in an exception."""
    try:
        ip_address(text)
    except ValueError:
        # ip_address rejects arbitrary text, including another user name.
        return False
    return True


def _submitter(content: pq, url: str) -> Tuple[str, Optional[str]]:
    """Read an unlinked name or the text and destination of one profile link."""
    label = content.text().strip()
    links = content('a')
    name = links.text().strip() if links else label
    if not name or len(links) > 1:
        raise ValueError('Missing or ambiguous submitter')

    # An owner can see Anonymous (name). The site can append an address even
    # without a profile. Neither the result nor an error should include it.
    if not links and re.match(r'Anonymous\s*\(', label):
        name = 'Anonymous'
    forms = (name, f'Anonymous ({name})') if links else (name,)
    if label not in forms:
        prefix, _, note = label.rpartition('(')
        if prefix.rstrip() not in forms or not note.endswith(')') or not _address_annotation(note[:-1].strip()):
            raise ValueError('Ambiguous submitter label')
    if not links:
        return name, None
    path, local = _link_path((links.attr('href') or '').strip(), url)
    if not local or not re.fullmatch(r'/user/[^/]+', path):
        raise ValueError('Invalid submitter link')
    return name, urljoin(url, path)


def _resource_links(links: pq, url: str, resource_id: int,
                    digest: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """Read only links belonging to this resource. Neither captions nor order identify a link."""
    path = f'/download/{resource_id}.torrent'
    download = magnet = None
    for link in links.items():
        href = (link.attr('href') or '').strip()
        # A listing uses icons to identify its columns. A detail footer can also contain plain links.
        if link('.fa-magnet') or (digest is not None and href.lower().startswith('magnet:')):
            if (link('.fa-download') or not _magnet_matches(href, digest)
                    or (magnet is not None and magnet != href)):
                raise ValueError('Invalid or conflicting magnet links')
            magnet = href
        else:
            target, local = _link_path(href, url)
            if not target.startswith('/download/') and not link('.fa-download'):
                continue
            if not local or target != path:
                raise ValueError('Invalid torrent download link')
            download = urljoin(url, path)
    return download, magnet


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
    :ivar comments: The number of comments, or ``None`` for an explicit placeholder.
        An ordinary row with no comment link counts as zero.
    :vartype comments: Optional[int]
    :ivar title: The decoded title, including repeated internal spaces.
    :vartype title: str
    :ivar url: The absolute URL of the detail page.
    :vartype url: str
    :ivar torrent_download_url: The absolute ``.torrent`` URL on this site for this ID,
        or ``None`` for a magnet-only resource.
    :vartype torrent_download_url: Optional[str]
    :ivar magnet_url: The magnet URI from the listing or verified hash redirect.
    :vartype magnet_url: str
    :ivar size_raw: The displayed size and unit. Use :attr:`size` for comparisons and byte conversion.
    :vartype size_raw: str
    :ivar timestamp: The upload instant in Unix seconds. Read :attr:`datetime_utc` for UTC
        or :attr:`datetime` for local time.
    :vartype timestamp: int
    :ivar seeders: The number of peers seeding, or ``None`` when unavailable.
    :vartype seeders: Optional[int]
    :ivar leechers: The number of peers downloading, or ``None`` when unavailable.
    :vartype leechers: Optional[int]
    :ivar downloads: The completed download count, or ``None`` when unavailable.
    :vartype downloads: Optional[int]
    :ivar is_trusted: Whether the page marks the uploader as trusted.
    :vartype is_trusted: bool
    :ivar is_remake: Whether the page marks this release as a remake.
    :vartype is_remake: bool
    :ivar is_hidden: Whether the page marks the resource as hidden. This flag cannot identify a complete series.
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
        >>> item.datetime_utc.isoformat()
        '2023-02-19T03:48:04+00:00'
        >>> item.is_hidden, item.is_trusted
        (False, True)
    """

    id: int
    category: Optional[Enum]
    comments: Optional[int]
    title: str
    url: str
    torrent_download_url: Optional[str]
    magnet_url: str
    size_raw: str
    timestamp: int
    seeders: Optional[int]
    leechers: Optional[int]
    downloads: Optional[int]
    is_trusted: bool
    is_remake: bool
    #: Whether the site marked this resource as hidden.
    is_hidden: bool
    category_raw: Optional[str] = None

    @property
    def datetime(self) -> dt.datetime:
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
    def datetime_utc(self) -> dt.datetime:
        """
        Read the upload time in UTC.

        This read-only property uses ``timestamp`` directly, so it works even if
        the host's local time zone is unknown. Use :attr:`datetime` for local display.

        :return: A timezone-aware datetime with a fixed UTC offset of zero.
        :rtype: datetime.datetime
        :raises TypeError: If a manually constructed item has a non-numeric timestamp.
        :raises ValueError: If the timestamp gives an invalid date.
        :raises OverflowError: If the timestamp is outside the supported range.
        :raises OSError: If the platform cannot convert the timestamp.
        """
        return dt.datetime.fromtimestamp(self.timestamp, dt.timezone.utc)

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
    :ivar information: The displayed text, including literal placeholders. A present empty
        cell gives ``''``. An omitted label and value give ``None`` and a format warning.
    :vartype information: Optional[str]
    :ivar torrent_download_url: The absolute ``.torrent`` URL on this site for this ID,
        or ``None`` for a magnet-only resource.
    :vartype torrent_download_url: Optional[str]
    :ivar magnet_url: The magnet URI matching ``info_hash``, or ``None`` if the detail page omits it.
    :vartype magnet_url: Optional[str]
    :ivar size_raw: The displayed size and unit. Use :attr:`size` for comparisons and byte conversion.
    :vartype size_raw: str
    :ivar timestamp: The upload instant in Unix seconds. Read :attr:`datetime_utc` for UTC
        or :attr:`datetime` for local time.
    :vartype timestamp: int
    :ivar seeders: The number of peers seeding, or ``None`` when unavailable.
    :vartype seeders: Optional[int]
    :ivar leechers: The number of peers downloading, or ``None`` when unavailable.
    :vartype leechers: Optional[int]
    :ivar downloads: The completed download count, or ``None`` when unavailable.
    :vartype downloads: Optional[int]
    :ivar is_trusted: Whether the page marks the uploader as trusted.
    :vartype is_trusted: bool
    :ivar is_remake: Whether the page marks this release as a remake.
    :vartype is_remake: bool
    :ivar is_hidden: Whether the heading marks the resource as hidden, independently of the uploader's status.
    :vartype is_hidden: bool
    :ivar info_hash: The 40 hexadecimal characters identifying the torrent, as displayed.
    :vartype info_hash: str
    :ivar submitter: The nonempty uploader name or anonymous label. A linked profile
        supplies its own name. The client omits address annotations from both forms.
    :vartype submitter: str
    :ivar submitter_url: The absolute profile URL on this site, or ``None`` for an unlinked name.
    :vartype submitter_url: Optional[str]
    :ivar description_md: The decoded Markdown with whitespace and literal placeholder text preserved.
        An empty element gives ``''``. A missing element gives ``None``.
    :vartype description_md: Optional[str]
    :ivar directory_tree: The root file or directory, or ``None`` if the site explicitly
        withholds the list. Use ``is not None`` to keep single files and empty folders.
    :vartype directory_tree: Optional[pynyaasi.client.directory.DirectoryTreeNode]
    :ivar file_list_unavailable_reason: The site's reason for omitting the list, either
        ``'unavailable'`` or ``'too_many_files'``. A present tree has no reason. This
        trailing argument defaults to ``None`` for callers constructing a resource.
    :vartype file_list_unavailable_reason: Optional[str]

    Example::

        >>> from pynyaasi.client import File, ResourceItem
        >>> from pynyaasi.nyaasi import CategoryType
        >>> resource = ResourceItem(
        ...     id=1, category=CategoryType.LITERATURE_ENGLISH, title='Demo',
        ...     information='', torrent_download_url=None,
        ...     magnet_url='magnet:?xt=urn:btih:' + '0' * 40, size_raw='1 Byte',
        ...     timestamp=1676778484, seeders=0, leechers=0, downloads=0,
        ...     is_trusted=True, is_remake=False, is_hidden=True, info_hash='0' * 40,
        ...     submitter='Anonymous', submitter_url=None, description_md='A & B',
        ...     directory_tree=File('readme.txt', '1 Byte'),
        ... )
        >>> tree = resource.directory_tree
        >>> if tree is not None:
        ...     print(tree.name, tree.size.raw)
        readme.txt 1 Byte
        >>> resource.file_list_unavailable_reason is None
        True
        >>> resource.description_md, resource.time == resource.datetime.isoformat()
        ('A & B', True)
        >>> resource.datetime_utc.isoformat()
        '2023-02-19T03:48:04+00:00'
        >>> resource.is_hidden, resource.is_trusted
        (True, True)
    """

    id: int
    category: Optional[Enum]
    title: str
    information: Optional[str]
    torrent_download_url: Optional[str]
    magnet_url: Optional[str]
    size_raw: str
    timestamp: int
    seeders: Optional[int]
    leechers: Optional[int]
    downloads: Optional[int]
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
    file_list_unavailable_reason: Optional[_FileListReason] = None

    @property
    def datetime(self) -> dt.datetime:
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
    def datetime_utc(self) -> dt.datetime:
        """
        Read the upload time in UTC.

        This read-only property uses ``timestamp`` directly, so it works even if
        the host's local time zone is unknown. Use :attr:`datetime` for local display.

        :return: A timezone-aware datetime with a fixed UTC offset of zero.
        :rtype: datetime.datetime
        :raises TypeError: If a manually constructed item has a non-numeric timestamp.
        :raises ValueError: If the timestamp gives an invalid date.
        :raises OverflowError: If the timestamp is outside the supported range.
        :raises OSError: If the platform cannot convert the timestamp.
        """
        return dt.datetime.fromtimestamp(self.timestamp, dt.timezone.utc)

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


# A label matching an output name could be a renamed field. Do not ignore it as an addition.
_RESULT_NAMES = {field.name for cls in (ResourceItem, ListItem) for field in fields(cls)}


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

    def __init__(self, session: Optional[requests.Session] = None, timeout: _Timeout = DEFAULT_TIMEOUT) -> None:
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
        self.timeout: _Timeout = timeout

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

    def _warn_missing_fields(self, item: Union[ListItem, ResourceItem], page: Optional[int],
                             detail_changes: Optional[Dict[str, str]] = None) -> None:
        """Warn once the complete result is usable, after hash verification and filtering."""
        operation = 'get_resource' if page is None else 'search'
        changes = {}
        if item.category is None:
            changes['category'] = 'Unknown category code'
        counters = _COUNTERS if isinstance(item, ListItem) else _STATISTICS
        for field in counters:
            if getattr(item, field) is None:
                changes[field] = 'Unavailable count'
        changes.update(detail_changes or {})
        for field, reason in changes.items():
            warnings.warn(NyaaFormatWarning(self.__endpoint__, operation, field, reason,
                                            page=page, resource_id=item.id), stacklevel=3)

    # noinspection PyShadowingBuiltins
    def iter_items_by_page(self, query: str = '', filter: _SiteOption = ..., category: _SiteOption = ...,
                           sort_by: Optional[Union[SortBy, str]] = None, order: Union[Order, str] = Order.DESC,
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

        The client matches cells to the table header. A disabled statistic or
        a recognised placeholder gives ``None`` and emits :class:`NyaaFormatWarning`
        for the affected field. Zero remains ``0``. An ambiguous layout or malformed
        number raises :class:`NyaaParseError`. See :ref:`unavailable-counts`.
        A download link must point to the displayed resource on this site. A row
        with just a magnet link keeps ``torrent_download_url=None``.

        For a complete hexadecimal or Base32 info hash, the client accepts either case and
        ignores surrounding whitespace. Other queries keep their original spelling and spacing.
        On a :ref:`hash redirect <hash-search>`, it verifies the target, displayed hash and
        magnet link before applying the category and filter. Page one yields a single
        :class:`ListItem` if the hit matches those options. Excluded hits and later pages
        with the same verified redirect yield no items. A new detail label or an
        omitted Information pair warns only when the client returns the hit.

        This method requests exactly the page you specify. If the page is past the end of
        a category, the site's HTTP error propagates. Use :meth:`iter_items` to follow a
        category to its last page automatically.

        Subclasses that delegate with the same arguments can transform the rows, for
        example with :func:`dataclasses.replace`. The end of a category or a verified
        hash search still applies to the enclosing :meth:`iter_items` call.

        :param query: The search query, defaults to ``''`` (everything).
        :type query: str, optional
        :param filter: The site's filter. Omitting it or passing ``...`` selects ``NO_FILTER``.
        :type filter: pynyaasi.nyaasi.enum.FilterType or pynyaasi.sukebei.enum.FilterType or str, optional
        :param category: The site's category. Omitting it or passing ``...`` selects ``ALL_CATEGORIES``.
        :type category: pynyaasi.nyaasi.enum.CategoryType or pynyaasi.sukebei.enum.CategoryType or str, optional
        :param sort_by: The sort key, defaults to ``None`` (the site's own ordering).
        :type sort_by: SortBy or str or None, optional
        :param order: The sort direction, defaults to ``Order.DESC``. Ignored unless ``sort_by`` is set.
        :type order: Order or str, optional
        :param page: The page to fetch, defaults to ``1``.
        :type page: int, optional
        :return: An iterator of :class:`ListItem` objects.
        :rtype: Iterator[ListItem]
        :raises TypeError: If an option belongs to another enum or has an unsupported type.
        :raises ValueError: If an option string is unknown.
        :raises NyaaFormatWarning: If the caller promotes a format warning to an error.
        :raises NyaaParseError: If the page is unrecognisable or a link or redirect cannot be verified.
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
            hit, changes = self._parse_hash_redirect(resp.request.url, document, digest, page)
            if page == 1 and self._matches_hash_filters(hit, params['c'], params['f']):
                if request is not None:
                    request.last = True
                self._warn_missing_fields(hit, page, changes)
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
        if not rows:
            if not any(header.text().strip() == 'Name' for header in headers.items()):
                raise NyaaParseError(self.__endpoint__, 'search', 'Unrecognisable empty table', page=page)
            return
        columns = _listing_columns(main_table, self.__endpoint__, page)
        # At the browse cap the sites show the same disabled button. Keep checking the
        # following response for the page-limit message there.
        all_categories = self.__category_class__.__members__.get('ALL_CATEGORIES')
        if (request is not None and query in ('', None) and all_categories is not None
                and params['c'] != all_categories.value and isinstance(page, int) and 1 <= page < 100):
            request.last = _is_last_category_page(document, page)
        for row in rows.items():
            cells = _listing_cells(row, columns, self.__endpoint__, page)
            is_trusted = bool(row.has_class('success'))
            is_remake = bool(row.has_class('danger'))
            is_hidden = bool(row.has_class('warning'))
            name = cells['name']
            ta = name.children('a:not(.comments)').eq(-1)
            comment_link = name.children('a.comments')
            title = ta.attr('title')
            try:
                url = urljoin(resp.request.url, ta.attr('href'))
                id_ = self._view_id(url)
            except ValueError as err:
                # urljoin and urlsplit reject malformed addresses in a title link.
                raise NyaaParseError(self.__endpoint__, 'search', 'Invalid title link', page=page) from err
            if not title or id_ is None or '#' in url:
                raise NyaaParseError(self.__endpoint__, 'search', 'Incomplete result row', page=page)
            if len(name.children()) != 1 + len(comment_link) or _direct_text(name):
                raise NyaaParseError(self.__endpoint__, 'search', 'Ambiguous title or comment link',
                                     page=page, resource_id=id_)
            row_category, category_raw = self._read_category(cells['category']('a'), id_, page)

            try:
                torrent_download_url, magnet_url = _resource_links(cells['link']('a'), resp.request.url, id_)
            except ValueError as err:
                # _resource_links rejects malformed addresses and conflicting link identities.
                raise NyaaParseError(self.__endpoint__, 'search', str(err),
                                     page=page, resource_id=id_) from err

            size_raw = cells['size'].text().strip()
            if not size_raw or not magnet_url:
                raise NyaaParseError(self.__endpoint__, 'search', 'Missing size or magnet link',
                                     page=page, resource_id=id_)
            try:
                if comment_link and urljoin(resp.request.url, comment_link.attr('href')) != url + '#comments':
                    raise NyaaParseError(self.__endpoint__, 'search', 'Mismatched comment link',
                                         page=page, resource_id=id_)
                comments = _count(comment_link) if comment_link else 0
                timestamp = _decimal(cells['date'].attr('data-timestamp') or '')
                seeders, leechers, downloads = (
                    _count(cells[key]) if key in cells else None for key in _STATISTICS
                )
            except ValueError as err:
                # urljoin rejects malformed addresses. _decimal and _count reject invalid numbers.
                raise NyaaParseError(self.__endpoint__, 'search', 'Invalid date or count',
                                     page=page, resource_id=id_) from err

            item = ListItem(
                id_, row_category, comments, title, url,
                torrent_download_url, magnet_url,
                size_raw, timestamp, seeders, leechers, downloads,
                is_trusted, is_remake, is_hidden, category_raw=category_raw,
            )
            self._warn_missing_fields(item, page)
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

    def _parse_hash_redirect(self, url: str, document: pq, digest: Optional[str],
                             page: int) -> Tuple[ListItem, Dict[str, str]]:
        """Read an exact hash hit from the response that Requests already followed."""
        id_ = self._view_id(url)
        if id_ is None:
            raise NyaaParseError(self.__endpoint__, 'search', 'Unexpected redirect target', page=page)

        resource, changes = self._parse_resource(id_, document, url, search_page=page)
        if digest is None or digest != resource.info_hash.lower():
            raise NyaaParseError(self.__endpoint__, 'search', 'Redirect does not match the requested hash',
                                 page=page, resource_id=id_)
        if resource.magnet_url is None:
            raise NyaaParseError(self.__endpoint__, 'search', 'Missing or inconsistent magnet link',
                                 page=page, resource_id=id_)

        try:
            comments = _count(document('#comments .panel-title'), heading=True)
        except ValueError as err:
            # _count rejects a missing or malformed comment heading.
            raise NyaaParseError(self.__endpoint__, 'search', 'Invalid comment count',
                                 page=page, resource_id=id_) from err
        return ListItem(
            id_, resource.category, comments, resource.title, urljoin(url, f'/view/{id_}'),
            resource.torrent_download_url, resource.magnet_url, resource.size_raw, resource.timestamp,
            resource.seeders, resource.leechers, resource.downloads,
            resource.is_trusted, resource.is_remake, resource.is_hidden, category_raw=resource.category_raw,
        ), changes

    # noinspection PyShadowingBuiltins
    def iter_items(self, query: str = '', filter: _SiteOption = ..., category: _SiteOption = ...,
                   sort_by: Optional[Union[SortBy, str]] = None, order: Union[Order, str] = Order.DESC,
                   from_page: int = 1) -> Iterator[ListItem]:
        """
        Yield each resource ID at most once while following successive pages.

        Results preserve the order in which IDs first appear. New uploads can
        move rows between requests. Deduplication removes repeats but cannot
        recover missed rows. Stop consuming the iterator to avoid later requests.
        As in :meth:`iter_items_by_page`, an unfamiliar category code emits
        :class:`NyaaFormatWarning` and leaves ``category_raw`` available.
        Each unavailable counter also emits this warning and has the value ``None``.
        A verified hit can also warn about an ignored detail label or missing Information.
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
        :param filter: The site's filter. Omitting it or passing ``...`` selects ``NO_FILTER``.
        :type filter: pynyaasi.nyaasi.enum.FilterType or pynyaasi.sukebei.enum.FilterType or str, optional
        :param category: The site's category. Omitting it or passing ``...`` selects ``ALL_CATEGORIES``.
        :type category: pynyaasi.nyaasi.enum.CategoryType or pynyaasi.sukebei.enum.CategoryType or str, optional
        :param sort_by: The sort key, defaults to ``None`` (the site's own ordering).
        :type sort_by: SortBy or str or None, optional
        :param order: The sort direction, defaults to ``Order.DESC``. Ignored unless ``sort_by`` is set.
        :type order: Order or str, optional
        :param from_page: The page number to start from, defaults to ``1``.
        :type from_page: int, optional
        :return: An iterator of :class:`ListItem` objects in first-seen order.
        :rtype: Iterator[ListItem]
        :raises TypeError: If an option belongs to another enum or has an unsupported type.
        :raises ValueError: If an option string is unknown.
        :raises NyaaFormatWarning: If the caller promotes a format warning to an error.
        :raises NyaaParseError: If the page is unrecognisable or a link or redirect cannot be verified.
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

        Pass the numeric ID from a listing on this site. The client identifies metadata,
        description and file panels by their contents, so a notice may precede or
        separate them. Download links are checked against the resource ID and site,
        and a magnet link must agree with the displayed hash. An unrelated footer link
        is ignored. These checks never request a linked file.

        A missing description gives ``description_md=None``. An explicit site message
        gives ``directory_tree=None`` with a ``file_list_unavailable_reason``. An
        unrecognisable page, damaged tree or malformed size raises :class:`NyaaParseError`.
        An unfamiliar category code emits
        :class:`NyaaFormatWarning` and returns the resource with ``category=None``
        and the original code in ``category_raw``. Each omitted or explicitly
        unavailable statistic also emits this warning. Its value is ``None``.
        An omitted Information pair gives ``information=None`` and a warning. The client
        ignores a well-paired new label with a warning. An unpaired, duplicated or
        conflicting label raises :class:`NyaaParseError`.

        :param id_: The ID of the resource.
        :type id_: int
        :return: A :class:`ResourceItem` with resource details.
        :rtype: ResourceItem
        :raises requests.HTTPError: If the site refuses the request or the ID is not found.
        :raises NyaaParseError: For an unreadable or ambiguous page, conflicting links or
            a redirect to another resource.
        :raises NyaaFormatWarning: If the caller promotes a format warning to an error.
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
        resource, changes = self._parse_resource(id_, _document(resp.text), resp.request.url)
        self._warn_missing_fields(resource, None, changes)
        return resource

    def _parse_resource(self, id_: int, page: pq, url: str, *,
                        search_page: Optional[int] = None) -> Tuple[ResourceItem, Dict[str, str]]:
        """Read the detail page shared by a direct lookup and a redirected search."""
        def error(reason: str) -> NyaaParseError:
            operation = 'search' if search_page is not None else 'get_resource'
            return NyaaParseError(self.__endpoint__, operation, reason, page=search_page, resource_id=id_)

        metadata, description_el, files = _resource_panels(page)
        if len(metadata) != 1 or len(files) != 1 or len(description_el) > 1:
            raise error('Missing or ambiguous resource panels')

        panel, = metadata
        heading = panel.children('.panel-heading')
        titles = heading.children('.panel-title')
        details = panel.children('.panel-body')
        if len(heading) != 1 or len(titles) != 1 or len(details) != 1:
            raise error('Missing or ambiguous resource heading or body')
        title = _direct_text(titles)
        # The template can put a textless edit button before the name.
        if (not title or _direct_text(heading) or _has_hidden_content(titles[0])
                or any(child.text().strip() for child in titles.children().items())):
            raise error('Missing or ambiguous resource title')
        is_trusted = panel.has_class('panel-success')
        is_remake = panel.has_class('panel-danger')
        # A hidden torrent only gets a dark gray heading.
        is_hidden = 'darkgray' in (heading.attr('style') or '').replace(' ', '').lower()

        # Keep recoverable changes with this response, including fields not exposed on ListItem.
        changes = {}
        arguments = {}
        if _direct_text(details) or details.children(':not(.row)'):
            raise error('Unexpected content outside resource rows')
        for row in details.children('.row').items():
            labels = list(row.children('.col-md-1').items())
            contents = list(row.children('.col-md-5').items())
            if (len(labels) != len(contents) or len(row.children()) != len(labels) + len(contents)
                    or len(row('.col-md-1, .col-md-5')) != len(row.children())
                    or _direct_text(row) or any(label.next() != value for label, value in zip(labels, contents))):
                raise error('Unpaired resource labels and values')

            for label, content in zip(labels, contents):
                if _has_hidden_content(label[0]):
                    raise error('Hidden resource label')
                label_text = _resource_label(label)
                key = _RESOURCE_FIELDS.get(label_text)
                if key is None:
                    if (not label_text or label_text in changes or label_text in _RESULT_NAMES
                            or hasattr(ResourceItem, label_text)):
                        raise error('Ambiguous resource label')
                    changes[label_text] = 'Ignored unfamiliar detail label'
                    continue
                if key in arguments:
                    raise error('Duplicate resource field')
                if label_text in {'submitter', 'info_hash', 'file_size'} and _has_hidden_content(content[0]):
                    raise error('Hidden resource field')
                if label_text == 'category':
                    arguments[key] = self._read_category(content('a'), id_, search_page, detail_url=url)
                elif label_text in {'date', 'seeders', 'leechers', 'completed'}:
                    try:
                        if label_text == 'date':
                            arguments[key] = _decimal(content.attr('data-timestamp') or '')
                        else:
                            arguments[key] = _count(content)
                    except ValueError as err:
                        # _decimal and _count reject empty and malformed numbers.
                        raise error('Invalid date or count') from err
                elif label_text == 'submitter':
                    try:
                        arguments[key], arguments['submitter_url'] = _submitter(content, url)
                    except ValueError as err:
                        # _submitter rejects conflicting names and invalid profile links.
                        raise error(str(err)) from err
                elif label_text in {'info_hash', 'file_size'}:
                    arguments[key] = _field_text(content[0])
                else:
                    arguments[key] = content.text().strip()

        for key in _STATISTICS:
            arguments.setdefault(key, None)
        if 'information' not in arguments:
            arguments['information'] = None
            changes['information'] = 'Missing optional detail field'
        if (not set(_RESOURCE_FIELDS.values()).issubset(arguments) or not arguments['size_raw']
                or not re.fullmatch('[a-fA-F0-9]{40}', arguments['info_hash'])):
            raise error('Incomplete or unrecognisable resource details')

        footer = panel.children('.panel-footer')
        if len(footer) > 1:
            raise error('Ambiguous resource footer')
        try:
            torrent_download_url, magnet_url = _resource_links(footer('a'), url, id_, arguments['info_hash'].lower())
        except ValueError as err:
            # _resource_links checks the magnet against the page hash before projecting a search hit.
            raise error(str(err)) from err

        # description
        # The site escapes the markdown source and the browser renders the text content of the div. Serializing the
        # inner html would escape & < > again, and PyQuery.text() would squash the line breaks, so take the text
        # content which lxml decoded.
        description_md = ''.join(description_el[0].itertext()) if len(description_el) else None

        try:
            _check_size(arguments['size_raw'])
            file_node, reason = _file_list(files[0])
        except (ValueError, OverflowError) as err:
            # _file_list rejects broken markup. SizeProxy can reject or overflow on a bad size.
            raise error('Invalid resource size or file list') from err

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
            file_list_unavailable_reason=reason,
            **arguments
        ), changes
