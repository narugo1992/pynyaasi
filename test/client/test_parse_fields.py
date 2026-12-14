"""
Tests of names, download links, descriptions and hidden torrents.

The pages are real ones (recorded in the cassettes, or fetched in live mode), changed only where the site would not let
an anonymous user see the case, i.e. hidden torrents, or where a real example is too rare to pin down, such as
a description with ``& < >`` or a file name mixing scripts and escaped characters.
"""
import re
import warnings
from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from pyquery import PyQuery as pq

from pynyaasi.client import File, SortBy, Order
from pynyaasi.nyaasi import NyaaSiClient, NYAASI_ENDPOINT
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import create_session, get_session


class _FakeSession:
    """Answers every request with the given html, the way ``requests.Session`` does."""

    def __init__(self, html):
        self._html = html

    def get(self, url, params=None, **kwargs):
        return SimpleNamespace(text=self._html, request=SimpleNamespace(url=url), history=[],
                               raise_for_status=lambda: None)


def _fetch(url):
    resp = get_session().get(url)
    resp.raise_for_status()
    return resp.text


@pytest.mark.unittest
class TestNames:
    @pytest.mark.parametrize('client_class, resource_id, folder', [
        pytest.param(NyaaSiClient, 1374, False, id='single-file'),
        pytest.param(SukebeiClient, 4783764, True, id='folder'),
    ])
    def test_names_match_original_text_nodes(self, client_class, resource_id, folder):
        pages = []

        def record(response, **kwargs):
            pages.append(response.text)

        with create_session() as session:
            session.hooks['response'].append(record)
            resource = client_class(session=session).get_resource(resource_id)

        html, = pages
        document = pq(html)
        title = ''.join(document('.panel-heading .panel-title')[0].itertext()).strip()
        assert '  ' in title
        assert resource.title == title
        tree = resource.directory_tree
        assert tree.is_folder is folder
        if folder:
            original = document('.torrent-file-list a.folder > i')[0].tail.strip()
            assert '  ' in original
            assert tree.name == original
            tree = tree[0]
        filename = document('.torrent-file-list li > i.fa-file')[0].tail.strip()
        assert '  ' in filename
        assert tree.name == filename
        assert tree.size.raw == document('.torrent-file-list .file-size').eq(0).text().strip('()')

    def test_detail_title_keeps_internal_spaces(self):
        pages = []

        def record(response, **kwargs):
            pages.append(response.text)

        with create_session() as session:
            session.hooks['response'].append(record)
            client = NyaaSiClient(session=session)
            resource = client.get_resource(2080519)
            heading = pq(pages[-1])('.panel-heading .panel-title')[0]
            raw_title = ''.join(heading.itertext()).strip()
            matches = list(client.iter_items_by_page('fire force S03E19'))

        assert raw_title.startswith('[EMBER]  Fire Force')
        assert resource.title == raw_title
        assert parse_qs(urlsplit(resource.magnet_url).query)['dn'] == [raw_title]
        tree = resource.directory_tree
        assert isinstance(tree, File)
        assert not tree
        assert tree.name == '[EMBER] Enen no Shouboutai S3 - 19.mkv'
        assert tree.size.raw == '353.7 MiB'
        # A live search can move this torrent off the page.
        for item in matches:
            if item.id == resource.id:
                assert item.title == resource.title

    def test_tree_names_preserve_spaces(self):
        page = pq(_fetch(f'{NYAASI_ENDPOINT}/view/1639366'))
        folder = page('.torrent-file-list a.folder > i')[0]
        files = page('.torrent-file-list li > i.fa-file')
        folder.tail = '\n   目录  A & B   \n'
        files[0].tail = '  some  filename.mkv  '
        files[1].tail = '  中文 & English.mkv  '
        client = NyaaSiClient(session=_FakeSession(page.outer_html(method='html')))
        tree = client.get_resource(1639366).directory_tree
        assert tree[0].name == 'some  filename.mkv'
        assert tree[0].size.raw == '1.1 GiB'
        assert tree[1].name == '中文 & English.mkv'
        assert tree[1].size.raw == '807.8 MiB'
        assert tree.name == '目录  A & B'


@pytest.mark.unittest
class TestMagnetOnlyTorrent:
    """No .torrent file means no download url, and not the url of the search page."""

    def test_list_item_without_torrent_file(self):
        client = SukebeiClient()
        # the oldest uploads of sukebei are magnet only
        items = list(client.iter_items_by_page(sort_by=SortBy.DATE, order=Order.ASC))
        assert len(items) == 75
        assert all(item.torrent_download_url is None for item in items), \
            [item.torrent_download_url for item in items if item.torrent_download_url is not None]
        assert all(item.magnet_url.startswith('magnet:?xt=urn:btih:') for item in items)

    def test_list_matches_resource(self):
        client = SukebeiClient()
        item = next(iter(client.iter_items_by_page(sort_by=SortBy.DATE, order=Order.ASC)))
        assert client.get_resource(item.id).torrent_download_url is None
        assert item.torrent_download_url is None

    def test_other_rows_keep_their_link(self):
        """A row without a download link must not change the rows around it."""
        html = _fetch(f'{NYAASI_ENDPOINT}/')
        # drop the download link of the first row only
        html, count = re.subn(r'<a href="/download/\d+\.torrent"><i class="fa fa-fw fa-download"></i></a>', '', html,
                              count=1)
        assert count == 1

        items = list(NyaaSiClient(session=_FakeSession(html)).iter_items_by_page())
        assert items[0].torrent_download_url is None
        for item in items[1:]:
            assert item.torrent_download_url == f'{NYAASI_ENDPOINT}/download/{item.id}.torrent'


@pytest.mark.unittest
class TestDescription:
    """The markdown source of the description comes back as it was written."""

    @pytest.mark.parametrize('original', [
        "> quoted line\n\nTom & Jerry <3 [link](https://example.com/?a=1&b=2)",
        "a < b && b > c\r\n\r\n    indented 'code' and \"quotes\"\n\n\n- item",
        "plain text",
        "",
    ])
    def test_round_trip(self, original):
        html = _fetch(f'{NYAASI_ENDPOINT}/view/1639366')
        # what the template of the site makes of a description: {{ description | escape | replace('\n', '&#10;') }}
        rendered = (original.replace('\r\n', '\n').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                    .replace('\n', '&#10;'))
        html, count = re.subn(r'(id="torrent-description">).*?(</div>)', lambda m: m.group(1) + rendered + m.group(2),
                              html, count=1, flags=re.S)
        assert count == 1

        resource = NyaaSiClient(session=_FakeSession(html)).get_resource(1639366)
        assert resource.description_md == original.replace('\r\n', '\n')

    def test_no_description_element(self):
        html = _fetch(f'{NYAASI_ENDPOINT}/view/1639366')
        html, count = re.subn(r'id="torrent-description"', 'id="something-else"', html, count=1)
        assert count == 1

        resource = NyaaSiClient(session=_FakeSession(html)).get_resource(1639366)
        assert resource.description_md is None


@pytest.mark.unittest
class TestHidden:
    """``is_batch`` was a misnomer, the fields say "hidden"."""

    def test_list_item_hidden(self):
        html = _fetch(f'{NYAASI_ENDPOINT}/')
        # nyaa marks the rows of hidden torrents with "warning", visible to the uploader and the moderators only
        html, count = re.subn(r'(<tbody>\s*<tr class=")\w+(")', r'\1warning\2', html, count=1)
        assert count == 1

        items = list(NyaaSiClient(session=_FakeSession(html)).iter_items_by_page())
        assert items[0].is_hidden is True
        assert not any(item.is_hidden for item in items[1:])

    def test_resource_hidden(self):
        html = _fetch(f'{NYAASI_ENDPOINT}/view/1639366')
        assert NyaaSiClient(session=_FakeSession(html)).get_resource(1639366).is_hidden is False

        # the heading of the panel of a hidden torrent is dark gray, there is no "panel-warning"
        html, count = re.subn(r'<div class="panel-heading"[^>]*>',
                              '<div class="panel-heading" style="background-color: darkgray;">', html, count=1)
        assert count == 1
        assert NyaaSiClient(session=_FakeSession(html)).get_resource(1639366).is_hidden is True

    def test_visibility_replaces_batch_alias(self):
        client = SukebeiClient()
        item = next(client.iter_items_by_page())
        resource = client.get_resource(item.id)
        for visible in (item, resource):
            hidden = replace(visible, is_hidden=True)
            with warnings.catch_warnings():
                warnings.simplefilter('error')
                assert visible.is_hidden is False
                assert hidden.is_hidden is True
            for sample in (visible, hidden):
                with pytest.raises(AttributeError):
                    _ = sample.is_batch
            assert not hasattr(type(visible), 'is_batch')

    def test_is_hidden_does_not_warn(self):
        item = next(iter(SukebeiClient().iter_items_by_page()))
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            assert item.is_hidden is False
