"""Compare public results with independent observations of the responses that produced them."""
import re
from base64 import b32decode
from dataclasses import dataclass, replace
from typing import Optional
from urllib.parse import parse_qs, urljoin, urlsplit

from lxml import html


class SiteMismatch(AssertionError):
    """A failed invariant with no search term, field value or page content in the diagnostic."""

    def __init__(self, location, invariant):
        self.location = location
        self.invariant = invariant
        super().__init__(location, invariant)


@dataclass(frozen=True)
class _Location:
    site: str
    operation: str
    page: Optional[int] = None
    resource_id: Optional[int] = None

    @property
    def url(self):
        return self.site + (f'/view/{self.resource_id}' if self.operation == 'get_resource' else '/')

    def require(self, condition, invariant):
        if not condition:
            raise SiteMismatch(self, invariant)


def _text(element):
    return element.text_content().strip()


def _category(location, cell, item):
    links = cell.xpath('.//a/@href')
    location.require(len(links) in (1, 2), 'category links')
    codes = []
    for href in links:
        target = urlsplit(urljoin(location.url, href))
        code = parse_qs(target.query, keep_blank_values=True).get('c', [])
        location.require(target.path == '/' and _local(location, target) and len(code) == 1, 'category target')
        codes.extend(code)
    location.require(codes[-1] == item.category_raw == getattr(item.category, 'value', None), 'category')
    location.require(len(codes) == 1 or codes[0] == codes[-1].split('_')[0] + '_0', 'parent category')


def _local(location, target):
    origin = urlsplit(location.site)
    default = 443 if origin.scheme == 'https' else 80
    source_port = origin.port if origin.port is not None else default
    target_port = target.port if target.port is not None else default
    return (target.username is None and target.scheme == origin.scheme and target.hostname == origin.hostname
            and target_port == source_port)


def magnet_hashes(link):
    """Compare the info hashes in exact topics, allowing both encodings and unrelated parameters."""
    topics = parse_qs(urlsplit(link).query).get('xt', [])
    prefix = 'urn:btih:'
    values = [topic[len(prefix):].lower() for topic in topics if topic.lower().startswith(prefix)]
    return {b32decode(value.upper()).hex() if re.fullmatch('[a-z2-7]{32}', value) else value for value in values}


def _links(location, container, item):
    hrefs = [h.strip() for h in container.xpath('.//a/@href')]
    targets = [urlsplit(urljoin(location.url, h)) for h in hrefs]
    downloads = [target for target in targets if target.path.startswith('/download/')]
    path = f'/download/{location.resource_id}.torrent'
    expected = location.site + path
    for target in downloads:
        location.require(_local(location, target) and target.path == path and not target.query and not target.fragment,
                         'download target')
    location.require(item.torrent_download_url == (expected if downloads else None), 'torrent_download_url')
    magnets = {h for h in hrefs if h.lower().startswith('magnet:')}
    location.require(magnets == ({item.magnet_url} if item.magnet_url else set()), 'magnet_url')
    for link in magnets:
        hashes = magnet_hashes(link)
        location.require(len(hashes) == 1 and re.fullmatch('[0-9a-f]{40}', next(iter(hashes))), 'magnet identity')
        if location.operation == 'get_resource':
            location.require(hashes == {item.info_hash.lower()}, 'detail info_hash')


def _count(cell):
    text = _text(cell)
    return None if text in ('-', 'Coming soon') else int(text)


# Use what the user sees and the sorting targets, independently of the client's hdr-* lookup.
_COUNTS = {'Seeders': 'seeders', 'Leechers': 'leechers', 'Completed downloads': 'downloads'}
_SORTS = {**_COUNTS, 'Comments': 'comments', 'Size': 'size', 'Date': 'id'}


def _rows(location, document):
    tables = document.cssselect('table.torrent-list')
    if not tables:
        location.require(document.xpath('//h3[normalize-space(.)="No results found"]'), 'empty search')
        return
    location.require(len(tables) == 1, 'results table')
    table, = tables
    headers = table.xpath('./thead/tr/th')
    names = [_text(th) or th.get('title') for th in headers]
    for label in ('Name', 'Category', 'Link', *_SORTS):
        location.require(names.count(label) == 1, 'column headings')
    for title, key in _SORTS.items():
        links = headers[names.index(title)].xpath('./a/@href')
        location.require(len(links) == 1 and parse_qs(urlsplit(links[0]).query).get('s') == [key], key + ' header')

    for row in table.xpath('./tbody/tr'):
        # Expand physical cells to logical columns. The comment link shares the title's cell.
        cells = []
        for cell in row.xpath('./td'):
            span = cell.get('colspan', '1')
            location.require(span in ('1', '2') and cell.get('rowspan', '1') == '1', 'cell span')
            cells.extend([cell] * int(span))
        location.require(len(cells) == len(names), 'column spans')
        fields = dict(zip(names, cells))
        location.require(fields['Name'] is fields['Comments'], 'comment span')
        titles = fields['Name'].xpath('./a[not(contains(@href, "#"))]')
        location.require(len(titles) == 1, 'title link')
        title, = titles
        resource_id = int(urlsplit(title.get('href')).path.split('/')[-1])
        yield replace(location, resource_id=resource_id), row, fields, title


def _check_row(location, row, fields, title, item):
    check = location.require
    check(item.title == _text(title), 'title')
    check(item.url == urljoin(location.site, title.get('href')), 'url')
    _category(location, fields['Category'], item)
    _links(location, fields['Link'], item)
    comments = fields['Comments'].xpath('./a[contains(@href, "#comments")]')
    check(len(comments) <= 1, 'comment links')
    if comments:
        check(urljoin(location.site, comments[0].get('href')) == item.url + '#comments', 'comment target')
    check(item.comments == (_count(comments[0]) if comments else 0), 'comments')
    check(item.timestamp == int(fields['Date'].get('data-timestamp')), 'timestamp')
    check(item.size_raw == _text(fields['Size']), 'size_raw')
    for title, key in _COUNTS.items():
        check(getattr(item, key) == _count(fields[title]), key)
    for style, key in [('success', 'is_trusted'), ('danger', 'is_remake'), ('warning', 'is_hidden')]:
        check(getattr(item, key) is (style in row.classes), key)


def check_listing(items, endpoint, responses, *, limit=None):
    """Compare items in first-seen order, retaining the counters from each ID's first response."""
    _Location(endpoint, 'search').require(responses, 'missing response')
    seen = {}
    trace = []
    for response in responses:
        url = urlsplit(response.url)
        page = int(parse_qs(url.query)['p'][0])
        location = _Location(endpoint, 'search', page)
        location.require(response.url.split('?')[0] == endpoint + '/' and response.status_code == 200, 'list response')
        document = html.fromstring(response.text)
        rows = list(_rows(location, document))
        ids = [entry[0].resource_id for entry in rows]
        location.require(len(ids) == len(set(ids)), 'duplicate row')
        trace.append((location, ids, document))
        for resource_id, entry in zip(ids, rows):
            seen.setdefault(resource_id, entry)

    _Location(endpoint, 'search').require([item.id for item in items] == list(seen)[:limit], 'row order')
    for item in items:
        _check_row(*seen[item.id], item)
    return trace


def check_search_end(trace, *, empty=False):
    """Follow the actual matches through the first empty page."""
    trace[0][0].require((len(trace) == 1) == empty, 'search matches')
    for index, (location, ids, _) in enumerate(trace, 1):
        location.require(location.page == index, 'search page order')
        location.require(bool(ids) == (index < len(trace)), 'natural search end')


def check_search_limit(trace):
    """After 12 full pages, the last 100 raw rows fill one full and one partial page."""
    trace[0][0].require(len(trace) >= 3, 'missing repeated search page')
    seen = set()
    for index, (location, ids, document) in enumerate(trace):
        location.require(location.page == 13 + index, 'search page order')
        location.require(len(ids) == (75 if index == 0 else 25), 'search result limit')
        # The displayed range tells us which page was served even when uploads move records.
        expected = '901-975' if index == 0 else '976-1000'
        summaries = [_text(s) for s in document.cssselect('.pagination-page-info')]
        active = [_text(page) for page in document.cssselect('.pagination .active')]
        location.require(active == ['13' if index == 0 else '14'] and len(summaries) == 1
                         and re.search(rf'\b{expected} out of 1000 results\b', summaries[0]), 'search range')
        location.require(bool(set(ids) - seen) == (index + 1 < len(trace)), 'repeated search page')
        seen.update(ids)


def check_browse_limit(trace, refusal):
    """The client must see two full pages, then the site's refusal of page 101."""
    location = trace[0][0]
    pages = [(source.page, len(ids)) for source, ids, _ in trace]
    location.require(pages == [(99, 75), (100, 75)], 'browse pages')
    last = replace(location, page=101)
    last.require(refusal.status_code == 403 and parse_qs(urlsplit(refusal.url).query).get('p') == ['101'],
                 'browse limit')


_FILE_STATES = {
    'File list': None,
    'File list is not available for this torrent.': 'unavailable',
    'Too many files to display.': 'too_many_files',
}


def _files(location, panels, item):
    headings = [h for panel in panels for h in panel.cssselect('.panel-heading .panel-title')
                if _text(h) in _FILE_STATES]
    location.require(len(headings) == 1, 'file list heading')
    heading, = headings
    reason = _FILE_STATES[_text(heading)]
    tree = item.directory_tree
    location.require(reason == item.file_list_unavailable_reason, 'file list reason')
    roots = heading.getparent().getparent().cssselect('.torrent-file-list > ul > li')
    if reason:
        location.require(tree is None and not roots, 'file list absence')
        return
    location.require(tree is not None and len(roots) == 1, 'file list root')
    pending = [(roots[0], tree)]
    while pending:
        row, node = pending.pop()
        folders = row.xpath('./a')
        location.require(node.is_folder == bool(folders), 'file list node kind')
        if folders:
            location.require(node.name == _text(folders[0]), 'file list folder')
            children = row.xpath('./ul/li')
            location.require(len(node) == len(children), 'file list children')
            pending.extend(zip(children, node))
        else:
            icon, = row.xpath('./i')
            size, = row.cssselect('span.file-size')
            location.require(node.name == icon.tail.strip() and node.size.raw == _text(size).strip('()'),
                             'file list entry')


def check_detail(item, endpoint, response):
    """Check the resource identified by the URL and visible field labels, regardless of panel order."""
    location = _Location(endpoint, 'get_resource', resource_id=item.id)
    check = location.require
    check(response.status_code == 200 and response.url == location.url, 'detail response')
    document = html.fromstring(response.text)
    panels = document.cssselect('body > .container > .panel')
    metadata = [p for p in panels if p.xpath('.//div[contains(@class,"col-md-1") and normalize-space(.)="Info hash:"]')]
    check(len(metadata) == 1, 'metadata panel')
    panel, = metadata
    heading, = panel.cssselect('.panel-heading .panel-title')
    check(item.title == _text(heading), 'title')
    check(item.is_trusted is ('panel-success' in panel.classes), 'is_trusted')
    check(item.is_remake is ('panel-danger' in panel.classes), 'is_remake')
    style = heading.getparent().get('style', '').lower().replace(' ', '')
    check(item.is_hidden is ('darkgray' in style), 'is_hidden')
    fields = {}
    for label in panel.cssselect('.row > .col-md-1'):
        key = _text(label)
        check(key not in fields and label.getnext() is not None, 'paired labels')
        fields[key] = label.getnext()
    _category(location, fields['Category:'], item)
    check(item.timestamp == int(fields['Date:'].get('data-timestamp')), 'timestamp')
    check(item.size_raw == _text(fields['File size:']), 'size_raw')
    check(item.info_hash == _text(fields['Info hash:']), 'info_hash')
    check(item.information == _text(fields['Information:']), 'information')
    submitter = fields['Submitter:']
    profiles = submitter.xpath('.//a')
    check(len(profiles) <= 1, 'submitter links')
    if profiles:
        name = _text(profiles[0])
        target = urlsplit(urljoin(response.url, profiles[0].get('href')))
        check(_local(location, target) and target.path.startswith('/user/'), 'submitter target')
        profile = endpoint + target.path
    else:
        name = _text(submitter)
        # An address annotation visible to moderators is never part of the name.
        if name.partition('(')[0].rstrip() == 'Anonymous':
            name = 'Anonymous'
        profile = None
    check(item.submitter == name, 'submitter')
    check(item.submitter_url == profile, 'submitter_url')
    for label, key in [('Seeders:', 'seeders'), ('Leechers:', 'leechers'), ('Completed:', 'downloads')]:
        check(getattr(item, key) == _count(fields[label]), key)
    footer, = panel.cssselect('.panel-footer')
    _links(location, footer, item)
    descriptions = document.cssselect('#torrent-description')
    check(len(descriptions) <= 1, 'description panel')
    check(item.description_md == (descriptions[0].text_content() if descriptions else None), 'description_md')
    _files(location, [p for p in panels if p is not panel], item)


def check_pair(row, detail, responses):
    """Compare the same resource across requests without equating counters or tracker lists."""
    listing, resource = responses
    site = urlsplit(listing.url)
    endpoint = f'{site.scheme}://{site.netloc}'
    check_listing([row], endpoint, [listing], limit=1)
    check_detail(detail, endpoint, resource)
    location = _Location(endpoint, 'get_resource', resource_id=row.id)
    location.require(row.category is detail.category, 'list/detail category')
    for field in ('id', 'category_raw', 'title', 'size_raw', 'timestamp', 'datetime_utc', 'torrent_download_url'):
        location.require(getattr(row, field) == getattr(detail, field), 'list/detail ' + field)
    location.require(magnet_hashes(row.magnet_url) == {detail.info_hash.lower()}, 'list/detail info_hash')
