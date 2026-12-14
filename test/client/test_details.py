"""Replay detail pages over loopback with one change to the recorded markup at a time."""
import json
import warnings
from copy import deepcopy
from dataclasses import replace
from typing import Optional, get_type_hints
from urllib.parse import parse_qs, urlsplit

import pytest
from lxml import html
from vcr.cassette import Cassette

from pynyaasi.client import Directory, File, NyaaFormatWarning, NyaaParseError, Order, ResourceItem, SortBy
from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import create_session
from test.testings.cassette import cassette_path, make_vcr
from test.testings.listing import LISTING_HEADER
from test.testings.local_server import Reply


class _Detail:
    """Send the same response through a direct request and a verified hash redirect."""

    def __init__(self, client, server, site):
        self.client = client
        self.server = server
        name = ('test/client/test_search_responses.py::TestHashSearch::'
                f'test_hash_redirect_yields_one_item[iter_items-hex-{site}]')
        tape = Cassette.load(path=cassette_path(name))
        self.query = parse_qs(urlsplit(tape.requests[0].uri).query)['q'][0]
        self.path = urlsplit(tape.requests[1].uri).path
        self.id = int(self.path.split('/')[-1])
        self.document = html.fromstring(tape.responses[1]['body']['string'].decode('utf-8'))
        self.metadata, self.description, self.files, self.comments = self.document.cssselect('body > .container > .panel')

    def reply(self):
        return Reply(body=html.tostring(self.document, encoding='unicode'))

    def get(self):
        self.server.script(self.reply(), Reply(403))
        item = self.client.get_resource(self.id)
        assert self.server.requests == [self.path]
        return item

    def search(self, **kwargs):
        self.server.script(Reply(302, headers={'Location': self.path}), self.reply(), Reply(403))
        hits = list(self.client.iter_items(self.query, **kwargs))
        assert [urlsplit(path).path for path in self.server.requests] == ['/', self.path]
        return hits

    def reject(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error', NyaaFormatWarning)
            with pytest.raises(NyaaParseError) as direct:
                self.get()
            assert self.server.requests == [self.path]
            with pytest.raises(NyaaParseError) as search:
                self.search()
            assert len(self.server.requests) == 2
        for exc, operation, page in [(direct.value, 'get_resource', None), (search.value, 'search', 1)]:
            assert (exc.site, exc.operation, exc.page, exc.resource_id) == (self.server.url, operation, page, self.id)
            assert self.query not in str(exc)


@pytest.fixture(params=[(NyaaSiClient, 'nyaa'), (SukebeiClient, 'sukebei')], ids=['nyaa', 'sukebei'])
def detail(request, local_server):
    client_class, site = request.param

    class Client(client_class):
        __endpoint__ = local_server.url

    with create_session(retries=0) as session:
        session.trust_env = False
        yield _Detail(Client(session=session), local_server, site)


_NOTICE = """<div class="panel panel-danger">
<div class="panel-heading"><h3 class="panel-title">Notice</h3></div>
<div class="panel-body"><ul><li><i class="fa-file"></i>decoy<span class="file-size">(1 Byte)</span></li></ul></div>
<div class="panel-footer"><a href="/help">Help</a></div></div>"""


@pytest.mark.unittest
class TestDetailPanels:
    def test_notice_before_file_list_preserves_tree(self, detail):
        folder = detail.files.cssselect('a.folder > i')[0]
        folder.tail = 'Folder  A'
        detail.files.cssselect('i.fa-file')[0].tail = 'Some  file'
        original = detail.get()
        assert isinstance(original.directory_tree, Directory)
        assert original.directory_tree.name == 'Folder  A'
        assert original.directory_tree[0].name == 'Some  file'
        detail.files.addprevious(html.fromstring(_NOTICE))
        assert detail.get() == original

    @pytest.mark.parametrize('position', ['first', 'middle', 'last', 'reverse'])
    def test_detail_and_hash_ignore_unrelated_panels(self, detail, position):
        original = detail.get()
        hit, = detail.search()
        assert hit.id == original.id == detail.id
        notice = html.fromstring(_NOTICE)
        if position == 'first':
            detail.metadata.addprevious(notice)
        elif position == 'middle':
            detail.description.addprevious(notice)
        elif position == 'last':
            detail.comments.addnext(notice)
        else:
            detail.metadata.addprevious(detail.comments)
            detail.description.addnext(detail.metadata)
            detail.description.addprevious(detail.files)
        assert detail.get() == original
        assert detail.search() == [hit]

    def test_single_file_and_no_description_panel(self, detail):
        root, = detail.files.cssselect('.torrent-file-list > ul')
        leaf = root.cssselect('li > i.fa-file')[0].getparent()
        root[:] = [leaf]
        leaf[0].tail = 'Single  file'
        original = detail.get()
        assert isinstance(original.directory_tree, File)
        assert original.directory_tree.name == 'Single  file'
        detail.files.addprevious(html.fromstring(_NOTICE))
        assert detail.get() == original
        detail.description.drop_tree()
        detail.comments.addnext(html.fromstring(_NOTICE))
        expected = replace(original, description_md=None)
        assert detail.get() == expected

    @pytest.mark.parametrize('field', ['metadata', 'description', 'files'])
    def test_competing_panels(self, detail, field):
        panel = getattr(detail, field)
        duplicate = deepcopy(panel)
        duplicate.set('class', 'panel panel-danger')
        panel.addnext(duplicate)
        detail.reject()

    @pytest.mark.parametrize('field', ['metadata', 'files'])
    def test_missing_panel(self, detail, field):
        panel = getattr(detail, field)
        panel.addnext(html.fromstring(_NOTICE))
        panel.drop_tree()
        detail.reject()

    @pytest.mark.parametrize('selector', ['.panel-heading', '.panel-title', '.panel-body'])
    def test_ambiguous_metadata(self, detail, selector):
        element, = detail.metadata.cssselect(selector)
        duplicate = deepcopy(element)
        duplicate.text = 'Contradiction'
        element.addnext(duplicate)
        detail.reject()


@pytest.mark.unittest
class TestDetailLinks:
    def test_help_does_not_replace_download(self, detail):
        resource = detail.get()
        hit, = detail.search()
        expected = f'{detail.server.url}/download/{detail.id}.torrent'
        assert hit.torrent_download_url == resource.torrent_download_url == expected
        footer, = detail.metadata.cssselect('.panel-footer')
        footer.append(html.fromstring('<a href="/help">Help</a>'))
        assert detail.get() == resource
        assert detail.search() == [hit]
        footer.remove(footer[0])
        assert detail.get() == replace(resource, torrent_download_url=None)
        assert detail.search() == [replace(hit, torrent_download_url=None)]

    def test_roles_come_from_links(self, detail):
        resource = detail.get()
        hit, = detail.search()
        footer, = detail.metadata.cssselect('.panel-footer')
        download, magnet = footer
        footer.insert(0, magnet)
        for node in (download, magnet):
            node[0].tail = '取得'
        for href in (resource.torrent_download_url, resource.torrent_download_url.split(':', 1)[1],
                     f'../download/{detail.id}.torrent'):
            download.set('href', href)
            assert detail.get() == resource
            assert detail.search() == [hit]
        # An icon alone and repeated links to exactly the same target are harmless.
        magnet[0].tail = download[0].tail = ''
        footer.append(deepcopy(download))
        footer.append(deepcopy(magnet))
        assert detail.get() == resource
        assert detail.search() == [hit]

    def test_missing_magnet_only_prevents_hash_projection(self, detail):
        original = detail.get()
        magnet, = detail.metadata.cssselect('.panel-footer a[href^="magnet:"]')
        magnet.drop_tree()
        assert detail.get() == replace(original, magnet_url=None)
        with pytest.raises(NyaaParseError) as caught:
            detail.search()
        assert (caught.value.resource_id, caught.value.page) == (detail.id, 1)

    @pytest.mark.parametrize('href', [
        '/download/99.torrent', 'https://example.invalid/download/{id}.torrent',
        '//example.invalid/download/{id}.torrent', 'http://user@{host}/download/{id}.torrent',
        'http://127.0.0.1:bad/download/{id}.torrent', 'http://[/download/{id}.torrent',
        '///download/{id}.torrent', 'http:///download/{id}.torrent', '/view/{id}', 'download/{id}.torrent',
        '/download/{id}.torrent.bak', '/download/{id}.torrent?other=1', '',
    ])
    def test_wrong_download_target(self, detail, href):
        download, = detail.metadata.cssselect('.panel-footer a[href^="/download/"]')
        download.set('href', href.format(id=detail.id, host=urlsplit(detail.server.url).netloc))
        detail.reject()

    @pytest.mark.parametrize('position', [0, 2])
    def test_competing_downloads(self, detail, position):
        footer, = detail.metadata.cssselect('.panel-footer')
        footer.insert(position, html.fromstring('<a href="/download/999.torrent">Other</a>'))
        detail.reject()

    @pytest.mark.parametrize('change', ['other-hash', 'other-scheme', 'duplicate', 'two-footers'])
    def test_conflicting_identity(self, detail, change):
        footer, = detail.metadata.cssselect('.panel-footer')
        magnet = footer[1]
        if change == 'two-footers':
            footer.addnext(deepcopy(footer))
        elif change == 'other-scheme':
            magnet.set('href', '/help')
        else:
            if change == 'duplicate':
                footer.insert(0, deepcopy(magnet))
            magnet.set('href', 'magnet:?xt=urn:btih:' + '0' * 40)
        detail.reject()

    @pytest.mark.parametrize('nyaa_record_mode', ['none'])
    @pytest.mark.parametrize('client_class, recording, rid', [
        (NyaaSiClient, 'nyaasi/test_client.py::TestNyaasiClient', 1174590),
        (SukebeiClient, 'sukebei/test_client.py::TestSukebeiClient', 3981804),
    ])
    def test_https_download_origin(self, client_class, recording, rid):
        # Only original HTTPS requests distinguish default ports from explicit non-default ones.
        path = cassette_path(f'test/{recording}::test_get_resource_1')
        for target in ('https://{host}:443', '//{host}:443', '//{host}:444', 'http://{host}'):
            with make_vcr('none').use_cassette(path) as tape:
                body = tape.responses[0]['body']
                doc = html.fromstring(body['string'].decode('utf-8'))
                link, = doc.cssselect('.panel-footer a[href^="/download/"]')
                host = tape.requests[0].host
                link.set('href', target.format(host=host) + link.get('href'))
                body['string'] = html.tostring(doc, encoding='utf-8')
                if target.endswith(':443'):
                    resource = client_class().get_resource(rid)
                    assert resource.torrent_download_url == f'https://{host}/download/{rid}.torrent'
                else:
                    with pytest.raises(NyaaParseError):
                        client_class().get_resource(rid)
                assert tape.play_count == 1

    @pytest.mark.parametrize('nyaa_record_mode', ['none'])
    def test_help_on_recorded_magnet_only_page(self):
        name = 'test/client/test_parse_fields.py::TestMagnetOnlyTorrent::test_list_matches_resource'
        with make_vcr('none').use_cassette(cassette_path(name)) as tape:
            body = tape.responses[1]['body']
            doc = html.fromstring(body['string'].decode('utf-8'))
            footer, = doc.cssselect('.panel-footer')
            footer.append(html.fromstring('<a href="/help">Help</a>'))
            body['string'] = html.tostring(doc, encoding='utf-8')
            client = SukebeiClient()
            item = next(client.iter_items_by_page(sort_by=SortBy.DATE, order=Order.ASC))
            resource = client.get_resource(item.id)
            assert resource.torrent_download_url == item.torrent_download_url is None
            assert resource.magnet_url == item.magnet_url
            assert tape.play_count == 2

    def test_listing_and_detail_agree_on_download_identity(self, detail):
        resource = detail.get()
        hit, = detail.search()
        links, = detail.metadata.cssselect('.panel-footer')
        # Keep the icons and hrefs, but use the list layout and a different button order.
        listing = html.fromstring(f"""<table class="torrent-list">{LISTING_HEADER}<tbody>
        <tr><td><a href="/?c={resource.category_raw}">Category</a></td>
        <td colspan="2"><a href="{detail.path}" title="Title">Title</a></td><td></td>
        <td>1 MiB</td><td data-timestamp="1676778484"></td><td>1</td><td>0</td><td>0</td></tr>
        </tbody></table>""")
        cell, = listing.xpath('//tbody/tr/td[3]')
        cell.extend(reversed(list(links)))
        cell.append(html.fromstring('<a href="/help">Help</a>'))

        def first():
            detail.server.script(Reply(body=html.tostring(listing, encoding='unicode')), Reply(403))
            return next(detail.client.iter_items_by_page())

        row = first()
        assert resource.torrent_download_url == row.torrent_download_url == hit.torrent_download_url
        assert resource.magnet_url == row.magnet_url == hit.magnet_url
        assert len(detail.server.requests) == 1
        cell[1].set('href', '/download/99.torrent')
        with pytest.raises(NyaaParseError) as caught:
            first()
        assert (caught.value.page, caught.value.resource_id) == (1, detail.id)
        assert len(detail.server.requests) == 1


def _add_pair(row, label, value, index=0):
    row.insert(index, html.fromstring(f'<div class="col-md-1">{label}:</div>'))
    row.insert(index + 1, html.fromstring(f'<div class="col-md-5">{value}</div>'))


def _information(detail):
    label, = detail.metadata.xpath('.//div[text()="Information:"]')
    return label, label.getnext()


def _check_changes(detail, records, page, fields):
    assert sorted(w.message.field for w in records) == sorted(fields)
    for record in records:
        assert record.category is NyaaFormatWarning
        change = record.message
        assert (change.site, change.resource_id, change.page) == (detail.server.url, detail.id, page)
        assert change.operation == ('get_resource' if page is None else 'search')
        assert change.reason
        assert detail.query not in str(change)
        assert 'private value' not in str(change)


@pytest.mark.unittest
class TestResourceFields:
    @pytest.mark.parametrize('position', ['first', 'last', 'new-row'])
    def test_new_label(self, detail, position):
        resource = detail.get()
        hit, = detail.search()
        body, = detail.metadata.cssselect('.panel-body')
        if position == 'new-row':
            body.append(html.fromstring('<div class="row"></div>'))
        row = body[0] if position == 'first' else body[-1]
        _add_pair(row, 'Views', '123', 0 if position == 'first' else len(row))
        with pytest.warns(NyaaFormatWarning) as records:
            actual = detail.get()
        assert actual == resource
        assert not hasattr(actual, 'views')
        _check_changes(detail, records, None, ['views'])
        with pytest.warns(NyaaFormatWarning) as records:
            assert detail.search() == [hit]
        _check_changes(detail, records, 1, ['views'])

    @pytest.mark.parametrize('label', [
        'Downloads', 'TimeStamp', 'Size raw', 'Submitter URL', 'ID', 'Title', 'Category raw', 'Info-hash',
        'Torrent download URL', 'Directory tree', 'Seeders', 'is hidden', 'Size', 'DateTime', 'Time', '',
    ])
    def test_conflicting_labels(self, detail, label):
        row = detail.metadata.cssselect('.row')[0]
        _add_pair(row, label, 'private value')
        detail.reject()

    @pytest.mark.parametrize('damage', ['duplicate', 'unpaired', 'missing-hash', 'damaged-value'])
    def test_unusable_pair(self, detail, damage):
        row = detail.metadata.cssselect('.row')[0]
        _add_pair(row, 'Page views', 'private value')
        if damage == 'duplicate':
            _add_pair(row, 'PAGE-views', '123', len(row))
        elif damage == 'unpaired':
            row.remove(row[1])
        elif damage == 'missing-hash':
            label, = detail.metadata.xpath('.//div[text()="Info hash:"]')
            label.getnext().drop_tree()
            label.drop_tree()
        else:
            _, value = _information(detail)
            value.drop_tree()
        detail.reject()

    def test_omitted_information(self, detail):
        resource = detail.get()
        hit, = detail.search()
        label, value = _information(detail)
        value.drop_tree()
        label.drop_tree()
        with pytest.warns(NyaaFormatWarning) as records:
            actual = detail.get()
        assert actual == replace(resource, information=None)
        _check_changes(detail, records, None, ['information'])
        with pytest.warns(NyaaFormatWarning) as records:
            assert detail.search() == [hit]
        _check_changes(detail, records, 1, ['information'])
        assert get_type_hints(ResourceItem)['information'] == Optional[str]

    def test_changes_are_reported_only_for_valid_results(self, detail):
        original = detail.get()
        label, value = _information(detail)
        value.drop_tree()
        label.drop_tree()
        row = detail.metadata.cssselect('.row')[0]
        _add_pair(row, 'Page views', 'private value')
        count, = detail.metadata.xpath('.//div[text()="Seeders:"]/following-sibling::div[1]')
        count[:] = []
        count.text = '-'
        with warnings.catch_warnings():
            warnings.simplefilter('error', NyaaFormatWarning)
            assert detail.search(category='2_0') == []
            with pytest.raises(NyaaFormatWarning):
                detail.get()
            query = detail.query
            detail.query = '0' * 40
            with pytest.raises(NyaaParseError):
                detail.search()
            detail.query = query
        fields = ['page_views', 'information', 'seeders']
        with pytest.warns(NyaaFormatWarning) as records:
            assert detail.get() == replace(original, information=None, seeders=None)
        _check_changes(detail, records, None, fields)
        with pytest.warns(NyaaFormatWarning) as records:
            hit, = detail.search()
        assert hit.seeders is None and hit.id == detail.id
        _check_changes(detail, records, 1, fields)

    def test_literal_empty_and_absent_text(self, detail):
        resource = detail.get()
        if isinstance(detail.client, NyaaSiClient):
            assert resource.description_md == '#### No description.'
            assert resource.information == 'http://www.mahou-shoujo.moe/'
        else:
            assert resource.information == 'No information.'

        label, value = _information(detail)
        description = detail.description.get_element_by_id('torrent-description')
        value[:] = []
        serialized = []
        with warnings.catch_warnings():
            warnings.simplefilter('error', NyaaFormatWarning)
            for information, markdown in [('No information.', '#### No description.'), ('', '')]:
                value.text = information
                description.text = markdown
                item = detail.get()
                assert item == replace(resource, information=information, description_md=markdown)
                serialized.append([item.information, item.description_md])
            description.drop_tree()
            assert detail.get().description_md is None
        value.drop_tree()
        label.drop_tree()
        with pytest.warns(NyaaFormatWarning) as records:
            item = detail.get()
        _check_changes(detail, records, None, ['information'])
        serialized.append([item.information, item.description_md])
        assert json.dumps(serialized) == '[["No information.", "#### No description."], ["", ""], [null, null]]'

    @pytest.mark.parametrize('nested', [
        '<div class="col-md-1">Completed:</div><div class="col-md-5">777</div>',
        '<div class="col-md-1">Info hash:</div>',
    ], ids=['nested-count', 'orphan-hash'])
    def test_new_field_cannot_hide_other_cells(self, detail, nested):
        row = detail.metadata.cssselect('.row')[0]
        _add_pair(row, 'Views', nested)
        detail.reject()

    def test_unknown_field_and_new_category_are_independent(self, detail):
        original = detail.get()
        row = detail.metadata.cssselect('.row')[0]
        _add_pair(row, 'Views', '123')
        category, = detail.metadata.xpath('.//div[text()="Category:"]/following-sibling::div[1]')
        category[:] = [html.fromstring('<a href="/?c=7_1">New</a>')]
        detail.metadata.addprevious(html.fromstring(_NOTICE))
        with pytest.warns(NyaaFormatWarning) as records:
            assert detail.get() == replace(original, category=None, category_raw='7_1')
        _check_changes(detail, records, None, ['category', 'views'])
        with pytest.warns(NyaaFormatWarning) as records:
            hit, = detail.search()
            assert hit.category is None and hit.category_raw == '7_1'
        _check_changes(detail, records, 1, ['category', 'views'])
