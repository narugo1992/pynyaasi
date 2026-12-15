import base64
import pickle
import warnings
from dataclasses import asdict, replace
from itertools import islice
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from pynyaasi.client import ListItem, NyaaFormatWarning, NyaaParseError, ResourceItem
from pynyaasi.nyaasi import CategoryType as NyaaCategory, NyaaSiClient, NYAASI_ENDPOINT
from pynyaasi.sukebei import CategoryType as SukebeiCategory, SukebeiClient, SUKEBEI_ENDPOINT
from pynyaasi.utils import create_session
from test.testings.checks import check_list_item
from test.testings.listing import LISTING_HEADER
from test.testings.local_server import Reply

_DIGEST = '6869cfa3a7c03e41d7004205deca7e6bf62630c6'
_BASE32 = base64.b32encode(bytes.fromhex(_DIGEST)).decode('ascii')
_SUKEBEI_DIGEST = '30f5d735857b5e38c0bc05cf93c02e5da95a7504'
_REDIRECT = Reply(302, headers={'Location': '/view/42'})
_DETAIL = f"""<html><body><div class="container">
<div class="panel panel-success">
  <div class="panel-heading"><h3 class="panel-title">A title</h3></div>
  <div class="panel-body"><div class="row">
    <div class="col-md-1">Category:</div><div class="col-md-5"><a href="/?c=1_4">Raw</a></div>
    <div class="col-md-1">Date:</div><div class="col-md-5" data-timestamp="1676778484"></div>
    <div class="col-md-1">Submitter:</div><div class="col-md-5">Anonymous</div>
    <div class="col-md-1">Information:</div><div class="col-md-5">None</div>
    <div class="col-md-1">File size:</div><div class="col-md-5">10 MiB</div>
    <div class="col-md-1">Seeders:</div><div class="col-md-5">4</div>
    <div class="col-md-1">Leechers:</div><div class="col-md-5">2</div>
    <div class="col-md-1">Completed:</div><div class="col-md-5">12</div>
    <div class="col-md-1">Info hash:</div><div class="col-md-5"><kbd>{_DIGEST}</kbd></div>
  </div></div>
  <div class="panel-footer"><a href="magnet:?xt=urn:btih:{_DIGEST}">Magnet</a></div>
</div>
<div class="panel"><div id="torrent-description">Description</div></div>
<div class="panel"><div class="panel-heading">
  <h3 class="panel-title">File list is not available for this torrent.</h3>
</div></div>
<div class="panel" id="comments"><h3 class="panel-title">Comments - 7</h3></div>
</div></body></html>"""


def _listing(item_id):
    return Reply(body=f"""<html><body><div class="container">
    <table class="torrent-list">{LISTING_HEADER}<tbody>
    <tr><td><a href="/?c=1_4">Raw</a></td><td colspan="2"><a href="/view/{item_id}" title="A title">A title</a></td>
    <td><a href="magnet:?xt=urn:btih:{_DIGEST}"><i class="fa-magnet"></i></a></td>
    <td>10 MiB</td><td data-timestamp="1676778484"></td><td>4</td><td>2</td><td>12</td></tr>
    </tbody></table></div></body></html>""")


def _local_client(server, client_class=NyaaSiClient):
    class Client(client_class):
        __endpoint__ = server.url

    return Client()


@pytest.mark.unittest
@pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
class TestPageRecognition:
    def test_both_empty_pages(self, local_server, client_class):
        client = _local_client(local_server, client_class)
        empty_table = '<table class="torrent-list"><thead><tr><th>Name</th></tr></thead><tbody></tbody></table>'
        for body in [
            '<html><body><div class="container"><h3>No results found</h3></div></body></html>',
            empty_table,
            f'<html><body><div class="container"><h3>No results found</h3>{empty_table}</div></body></html>',
        ]:
            local_server.script(Reply(body=body))
            assert list(client.iter_items('nothing here')) == []
            assert len(local_server.requests) == 1

    @pytest.mark.parametrize('table_class', ['torrent-list', 'search-results'])
    @pytest.mark.parametrize('page', [1, 2])
    def test_empty_heading_with_visible_results(self, local_server, client_class, table_class, page):
        body = _listing(42).body.replace('torrent-list', table_class)
        body = body.replace('<table', '<h3>No results found</h3><table')
        client = _local_client(local_server, client_class)
        if page == 1:
            local_server.script(Reply(body=body))
            items = client.iter_items_by_page()
        else:
            absolute = body.replace('/view/42', local_server.url + '/view/42')
            wrapped = absolute.replace('<h3>', '<div class="table-responsive"><h3>')
            local_server.script(_listing(41), Reply(body=wrapped.replace('</table>', '</table></div>')))
            items = client.iter_items()
            assert next(items).id == 41
        with pytest.raises(NyaaParseError) as caught:
            next(items)
        assert caught.value.page == page
        assert len(local_server.requests) == page

    def test_empty_table_with_unrecognised_header(self, local_server, client_class):
        table = '<table class="torrent-list"><thead><tr><th>Maintenance</th></tr></thead><tbody></tbody></table>'
        local_server.script(_listing(41), Reply(body=table))
        items = _local_client(local_server, client_class).iter_items()
        assert next(items).id == 41
        with pytest.raises(NyaaParseError) as caught:
            next(items)
        assert caught.value.page == 2

    def test_unrecognised_page(self, local_server, client_class):
        client = _local_client(local_server, client_class)
        local_server.script(Reply(body='<html><body>Maintenance</body></html>'))
        with pytest.raises(NyaaParseError) as caught:
            list(client.iter_items('fire force'))
        assert caught.value.page == 1
        with pytest.raises(NyaaParseError) as caught:
            list(client.iter_items_by_page('fire force', page=3))
        error = caught.value
        assert (error.site, error.operation, error.page) == (local_server.url, 'search', 3)
        assert error.resource_id is None
        assert error.reason and error.reason in str(error)
        assert 'page 3' in str(error)
        assert 'fire force' not in str(error) and 'Maintenance' not in str(error)

    def test_unrecognised_page_after_one_hit(self, local_server, client_class):
        local_server.script(_listing(42), Reply(body='<html><body>Maintenance</body></html>'))
        items = _local_client(local_server, client_class).iter_items('fire force')
        assert next(items).id == 42
        with pytest.raises(NyaaParseError) as caught:
            next(items)
        assert caught.value.operation == 'search'
        assert caught.value.page == 2
        assert len(local_server.requests) == 2

    def test_unrecognised_page_on_lookup(self, local_server, client_class):
        local_server.script(Reply(body='<html><body>Maintenance</body></html>'))
        with pytest.raises(NyaaParseError) as caught:
            _local_client(local_server, client_class).get_resource(42)
        error = caught.value
        assert (error.site, error.operation, error.resource_id) == (local_server.url, 'get_resource', 42)
        assert error.page is None
        assert 'resource 42' in str(error) and 'Maintenance' not in str(error)

    def test_unrecognised_page_after_redirect(self, local_server, client_class):
        local_server.script(_REDIRECT, Reply(body='<html><body>Maintenance</body></html>'))
        with pytest.raises(NyaaParseError) as caught:
            list(_local_client(local_server, client_class).iter_items(_DIGEST))
        error = caught.value
        assert (error.operation, error.page, error.resource_id) == ('search', 1, 42)
        assert len(local_server.requests) == 2

    @pytest.mark.parametrize('other_site', [False, True])
    def test_detail_redirect_must_preserve_identity(self, local_server, client_class, other_site):
        url = local_server.url.replace('127.0.0.1', 'localhost') + '/view/7' if other_site else '/view/42'
        local_server.script(Reply(302, headers={'Location': url}), Reply(body=_DETAIL))
        with pytest.raises(NyaaParseError) as caught:
            _local_client(local_server, client_class).get_resource(7)
        error = caught.value
        assert (error.operation, error.resource_id, error.page) == ('get_resource', 7, None)
        assert len(local_server.requests) == 2

    def test_same_resource_redirect(self, local_server, client_class):
        redirect = Reply(302, headers={'Location': '/view/42?canonical=1'})
        local_server.script(redirect, Reply(body=_DETAIL))
        assert _local_client(local_server, client_class).get_resource(42).id == 42
        local_server.script(_REDIRECT, Reply(404))
        with pytest.raises(requests.HTTPError) as caught:
            _local_client(local_server, client_class).get_resource(7)
        assert caught.value.response.status_code == 404


@pytest.mark.unittest
class TestSearchRefusal:
    @pytest.mark.parametrize('query', ['fire force', ''])
    def test_forbidden_continuation(self, local_server, query):
        local_server.script(_listing(42), Reply(403, body='Access denied'))
        items = _local_client(local_server).iter_items(query)
        assert next(items).id == 42
        with pytest.raises(requests.HTTPError) as caught:
            next(items)
        assert caught.value.response.status_code == 403
        assert caught.value.response.text == 'Access denied'
        assert len(local_server.requests) == 2

    def test_explicit_limit_page(self, local_server):
        message = "You've exceeded the maximum number of pages. Please make your search query less broad."
        local_server.script(Reply(403, body=message))
        with pytest.raises(requests.HTTPError) as caught:
            list(_local_client(local_server).iter_items_by_page(page=101))
        assert caught.value.response.status_code == 403


@pytest.mark.unittest
class TestIncompletePage:
    def test_error_context_survives_pickle(self, local_server):
        local_server.script(_REDIRECT, Reply(body='<html><body>Maintenance</body></html>'))
        with pytest.raises(NyaaParseError) as caught:
            list(_local_client(local_server).iter_items(_DIGEST))
        restored = pickle.loads(pickle.dumps(caught.value))
        assert (restored.site, restored.operation) == (local_server.url, 'search')
        assert (restored.page, restored.resource_id) == (1, 42)
        assert restored.reason == caught.value.reason
        assert str(restored) == str(caught.value)

    @pytest.mark.parametrize('content', [
        pytest.param('Maintenance', id='text'),
        pytest.param('<div><a href="/view/42">A title</a></div>', id='changed-row'),
    ])
    def test_nonempty_body_without_result_rows(self, local_server, content):
        table = f'<table class="torrent-list"><thead><tr><th>Name</th></tr></thead><tbody>{content}</tbody></table>'
        local_server.script(_listing(42), Reply(body=table))
        items = _local_client(local_server).iter_items('fire force')
        assert next(items).id == 42
        with pytest.raises(NyaaParseError) as caught:
            next(items)
        assert caught.value.page == 2

    @pytest.mark.parametrize('body', [
        pytest.param('', id='empty'),
        pytest.param('<!-- offline -->', id='comment'),
        pytest.param('<!DOCTYPE html>', id='doctype'),
        pytest.param('<?xml version="1.0" encoding="UTF-8"?><error />', id='xml'),
    ])
    def test_missing_document(self, local_server, body):
        local_server.script(Reply(body=body))
        client = _local_client(local_server)
        with pytest.raises(NyaaParseError) as caught:
            list(client.iter_items('fire force'))
        assert caught.value.page == 1
        with pytest.raises(NyaaParseError) as caught:
            client.get_resource(42)
        assert caught.value.resource_id == 42

    @pytest.mark.parametrize('body', [
        pytest.param('<script>message = "No results found"</script>', id='script'),
        pytest.param('<html><body><h3>Maintenance</h3></body></html>', id='unrelated-heading'),
        pytest.param('<form><h3>No results found</h3></form>', id='unrelated-form'),
        pytest.param(_listing(42).body.replace('torrent-list', 'search-results'), id='renamed-table'),
        pytest.param(_listing(42).body.replace('tbody', 'tfoot'), id='missing-body'),
        pytest.param('<table class="torrent-list"><tbody></tbody></table>', id='missing-header'),
        pytest.param(_listing(42).body.replace('/view/42', '/view/oops'), id='missing-id'),
        pytest.param(_listing(42).body.replace('/view/42', 'https://elsewhere.invalid/view/42'), id='other-site'),
        pytest.param(_listing(42).body.replace('data-timestamp', 'data-date'), id='missing-date'),
        pytest.param(_listing(42).body.replace('?c=', '?category='), id='missing-category'),
        pytest.param(_listing(42).body.replace('<td>12</td>', ''), id='missing-count'),
        pytest.param(_listing(42).body.replace('fa-magnet', 'unknown'), id='missing-magnet'),
        pytest.param(_listing(42).body.replace('10 MiB', ''), id='missing-size'),
    ])
    def test_incomplete_listing(self, local_server, body):
        local_server.script(Reply(body=body))
        with pytest.raises(NyaaParseError) as caught:
            list(_local_client(local_server).iter_items_by_page())
        assert caught.value.operation == 'search'
        assert caught.value.page == 1

    @pytest.mark.parametrize('body', [
        pytest.param(_DETAIL.split('<div class="panel-body">')[0], id='heading-only'),
        pytest.param(_DETAIL.replace('A title', ''), id='missing-title'),
        pytest.param(_DETAIL.replace('col-md-5', 'value', 1), id='unpaired-label'),
        pytest.param(_DETAIL.replace('data-timestamp', 'data-date'), id='missing-date'),
        pytest.param(_DETAIL.replace('?c=', '?category='), id='missing-category'),
        pytest.param(_DETAIL.replace('Info hash:', 'Info:'), id='missing-hash'),
        pytest.param(_DETAIL.replace(_DIGEST, 'incomplete'), id='incomplete-hash'),
        pytest.param(_DETAIL.replace('10 MiB', ''), id='missing-size'),
        pytest.param(_DETAIL.replace('>12</div>', '>?</div>'), id='unreadable-count'),
    ])
    def test_incomplete_detail(self, local_server, body):
        local_server.script(Reply(body=body))
        with pytest.raises(NyaaParseError) as caught:
            _local_client(local_server).get_resource(42)
        assert caught.value.resource_id == 42
        assert caught.value.operation == 'get_resource'

    @pytest.mark.parametrize('entry', [
        pytest.param('unknown', id='unrecognised-file'),
        pytest.param('<i class="fa-file"></i>movie.mkv', id='missing-file-size'),
        pytest.param('<i class="fa-file"></i><span class="file-size">(1 GiB)</span>', id='missing-file-name'),
    ])
    def test_incomplete_file(self, local_server, entry):
        body = _DETAIL.replace('File list is not available for this torrent.</h3>\n</div>',
                               f'File list</h3></div><div class="panel-body torrent-file-list">'
                               f'<ul><li>{entry}</li></ul></div>')
        local_server.script(Reply(body=body))
        with pytest.raises(NyaaParseError) as caught:
            _local_client(local_server).get_resource(42)
        assert caught.value.resource_id == 42

    @pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
    def test_new_category_cannot_be_requested(self, local_server, client_class):
        client = _local_client(local_server, client_class)
        with pytest.raises(ValueError, match='7_1'):
            list(client.iter_items(category='7_1'))
        assert not local_server.requests


@pytest.mark.unittest
@pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
class TestDisplayedStatus:
    @pytest.mark.parametrize('style, hidden, trusted, remake', [
        pytest.param('default', False, False, False, id='ordinary'),
        pytest.param('warning', True, False, False, id='hidden'),
        pytest.param('success', False, True, False, id='trusted'),
        pytest.param('danger', False, False, True, id='remake'),
    ])
    def test_listing_row_style(self, local_server, client_class, style, hidden, trusted, remake):
        body = _listing(42).body.replace('<tr><td>', f'<tr class="{style}"><td>')
        local_server.script(Reply(body=body))
        item, = _local_client(local_server, client_class).iter_items_by_page()
        assert item.is_hidden is hidden
        assert item.is_trusted is trusted
        assert item.is_remake is remake

    @pytest.mark.parametrize('hidden', [False, True], ids=['visible', 'hidden'])
    @pytest.mark.parametrize('style, trusted, remake', [
        pytest.param('default', False, False, id='ordinary'),
        pytest.param('success', True, False, id='trusted'),
        pytest.param('danger', False, True, id='remake'),
    ])
    def test_detail_and_hash_hit_share_flags(self, local_server, client_class, style, trusted, remake, hidden):
        body = _DETAIL.replace('panel-success', 'panel-' + style)
        if hidden:
            body = body.replace('class="panel-heading"', 'class="panel-heading" style="background-color: darkgray;"')
        client = _local_client(local_server, client_class)
        local_server.script(Reply(body=body))
        resource = client.get_resource(42)
        assert local_server.requests == ['/view/42']

        local_server.script(_REDIRECT, Reply(body=body))
        hit, = client.iter_items(_DIGEST)
        assert [urlsplit(path).path for path in local_server.requests] == ['/', '/view/42']
        for item in (resource, hit):
            assert item.is_hidden is hidden
            assert item.is_trusted is trusted
            assert item.is_remake is remake


@pytest.mark.unittest
class TestHashSearch:
    @pytest.mark.parametrize('query, expected', [
        (_DIGEST.upper() + '\n', _DIGEST),
        (' \t' + _DIGEST + '\r\n', _DIGEST),
        (_BASE32.lower(), _BASE32),
        ('\u3000' + _BASE32.swapcase() + '\n', _BASE32),
    ])
    def test_copied_hash_is_normalised_before_search(self, local_server, query, expected):
        local_server.script(_REDIRECT, Reply(body=_DETAIL))
        hits = _local_client(local_server).iter_items(query)
        assert local_server.requests == []
        hit, = hits
        assert hit.id == 42
        search, detail = local_server.requests
        assert parse_qs(urlsplit(search).query)['q'] == [expected]
        assert detail == '/view/42'

    @pytest.mark.parametrize('query', [
        None, '  fire  force\t', 'a' * 31 + '0', _DIGEST + 'x', '  ' + _DIGEST[:20] + ' ' + _DIGEST[20:],
    ])
    def test_ordinary_query_is_sent_verbatim(self, local_server, query):
        local_server.script(_listing(42))
        item, = _local_client(local_server).iter_items_by_page(query)
        assert item.id == 42
        search, = local_server.requests
        assert parse_qs(urlsplit(search).query).get('q', [None]) == [query]

    @pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
    @pytest.mark.parametrize('style, category, quality, accepted', [
        ('success', '1_4', 'trusted_only', True),
        ('success', '1_0', '2', True),
        ('success', '1_1', '0', False),
        ('success', '2_0', '0', False),
        ('default', '0_0', '2', False),
        ('danger', '1_4', 'no_remakes', False),
        ('default', '1_0', '1', True),
        ('danger', '0_0', '0', True),
    ])
    def test_verified_hit_respects_search_options(self, local_server, client_class, style, category, quality, accepted):
        detail = _DETAIL.replace('panel-success', 'panel-' + style)
        local_server.script(_REDIRECT, Reply(body=detail), _listing(777))
        client = _local_client(local_server, client_class)
        hits = list(client.iter_items(_DIGEST, category=category, filter=quality))
        assert [item.id for item in hits] == ([42] if accepted else [])
        assert len(local_server.requests) == 2

    def test_excluded_hit_still_requires_valid_identity(self, local_server):
        detail = _DETAIL.replace('urn:btih:' + _DIGEST, 'urn:btih:' + '0' * 40)
        local_server.script(_REDIRECT, Reply(body=detail))
        with pytest.raises(NyaaParseError) as caught:
            list(_local_client(local_server).iter_items_by_page(_DIGEST, category='2_0'))
        assert (caught.value.page, caught.value.resource_id) == (1, 42)

    @pytest.mark.parametrize('client_class, query, expected_id', [
        pytest.param(NyaaSiClient, _DIGEST + '\n', 1639366, id='nyaa'),
        pytest.param(SukebeiClient, base64.b32encode(bytes.fromhex(_SUKEBEI_DIGEST)).decode('ascii').lower(),
                     3973877, id='sukebei'),
    ])
    def test_pasted_hash_matches_in_parent_category(self, client_class, query, expected_id):
        hit, = client_class().iter_items(query, category='1_0')
        assert hit.id == expected_id

    @pytest.mark.parametrize('client_class, query, category', [
        pytest.param(NyaaSiClient, _DIGEST, '3_1', id='nyaa'),
        pytest.param(SukebeiClient, _SUKEBEI_DIGEST, '1_3', id='sukebei'),
    ])
    def test_hash_redirect_outside_requested_category(self, client_class, query, category):
        hits = client_class().iter_items_by_page(query, category=category, filter='trusted_only', sort_by='comments')
        assert list(hits) == []

    @pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
    @pytest.mark.parametrize('extra', [Reply(403, body='refused'), _listing(777)], ids=['refusal', 'extra-row'])
    @pytest.mark.parametrize('forward', ['yield-from', 'for-loop', 'replace'])
    def test_forwarded_hash_hit_stops_pagination(self, local_server, client_class, extra, forward):
        class ForwardingClient(client_class):
            __endpoint__ = local_server.url

            def iter_items_by_page(self, *args, **kwargs):
                rows = super().iter_items_by_page(*args, **kwargs)
                if forward == 'yield-from':
                    yield from rows
                else:
                    for row in rows:
                        yield replace(row) if forward == 'replace' else row

        local_server.script(_REDIRECT, Reply(body=_DETAIL), extra)
        hit, = ForwardingClient().iter_items(_DIGEST)
        assert hit.id == 42
        assert type(hit) is ListItem
        assert ListItem(**asdict(hit)) == hit
        assert len(local_server.requests) == 2

    @pytest.mark.parametrize('client_class, endpoint, digest, expected_id, category, title, timestamp, size', [
        pytest.param(NyaaSiClient, NYAASI_ENDPOINT, _DIGEST,
                     1639366, NyaaCategory.ANIME_RAW, '[AI-Raws] 炎炎ノ消防隊 / Fire Force S1 BDRip 1080p MKV',
                     1676778484, '20.6 GiB', id='nyaa'),
        pytest.param(SukebeiClient, SUKEBEI_ENDPOINT, _SUKEBEI_DIGEST,
                     3973877, SukebeiCategory.ART_ANIME, "Tina mercenaire de l'espace - French [DVDFRA] -LTPD",
                     1696677898, '2.3 GiB', id='sukebei'),
    ])
    @pytest.mark.parametrize('method, encoding', [('iter_items', 'hex'), ('iter_items_by_page', 'base32')])
    def test_hash_redirect_yields_one_item(self, client_class, endpoint, digest, expected_id,
                                           category, title, timestamp, size, method, encoding):
        query = digest if encoding == 'hex' else base64.b32encode(bytes.fromhex(digest)).decode('ascii')
        paths = []

        def record(response, **kwargs):
            paths.append(urlsplit(response.url).path)

        with create_session() as session:
            session.hooks['response'].append(record)
            client = client_class(session=session)
            items = getattr(client, method)(query)
            assert paths == []
            hits = list(islice(items, 2))

        assert [item.id for item in hits] == [expected_id]
        assert paths == ['/', f'/view/{expected_id}']
        item, = hits
        assert isinstance(item, ListItem)
        assert item.category is category
        assert item.title == title
        assert item.timestamp == timestamp
        assert item.size_raw == size
        assert digest in item.magnet_url
        check_list_item(item, endpoint, type(category))

    def test_hash_redirect_request_count(self, local_server):
        local_server.script(_REDIRECT, Reply(body=_DETAIL))
        hits = _local_client(local_server).iter_items(_DIGEST.upper())
        assert local_server.requests == []
        item, = hits
        assert item.id == 42
        assert item.url == local_server.url + '/view/42'
        assert item.is_trusted
        assert item.comments == 7
        assert item.torrent_download_url is None
        assert [urlsplit(path).path for path in local_server.requests] == ['/', '/view/42']

    def test_listing_and_redirect_keep_the_same_title(self, local_server):
        title = 'Movie  A &amp; B'
        listing = _listing(42).body.replace('A title', title)
        detail = _DETAIL.replace('A title', '\n  ' + title + '  \n')
        local_server.script(Reply(body=listing), _REDIRECT, Reply(body=detail))
        client = _local_client(local_server)
        listed, = client.iter_items_by_page('Movie')
        hit, = client.iter_items(_DIGEST)
        assert listed.id == hit.id == 42
        assert listed.title == hit.title == 'Movie  A & B'

    def test_explicit_later_hash_page(self, local_server):
        client = _local_client(local_server)
        for items in [client.iter_items_by_page(_DIGEST, page=2), client.iter_items(_DIGEST, from_page=2)]:
            local_server.script(_REDIRECT, Reply(body=_DETAIL))
            assert list(items) == []
            search, detail = local_server.requests
            assert 'p=2' in search
            assert detail == '/view/42'

    @pytest.mark.parametrize('query', [_DIGEST, '0' * 32])
    def test_hash_shaped_query_can_page(self, local_server, query):
        local_server.script(_listing(1), _REDIRECT, Reply(body=_DETAIL), _listing(2), _listing(2))
        client = _local_client(local_server)
        normal = client.iter_items(query)
        hit = client.iter_items(_DIGEST)
        assert next(normal).id == 1
        assert next(hit).id == 42
        assert [item.id for item in normal] == [2]
        assert list(hit) == []
        assert len(local_server.requests) == 5

    @pytest.mark.parametrize('query, target', [
        ('fire force', '/view/42'),
        ('0' * 40, '/view/42'),
        ('0' * 32, '/view/42'),
        (_DIGEST, '/view/oops'),
        (_DIGEST, '/login'),
        (_DIGEST, 'other-site'),
    ])
    def test_wrong_redirect_target(self, local_server, query, target):
        if target == 'other-site':
            target = local_server.url.replace('127.0.0.1', 'localhost') + '/view/42'
        local_server.script(Reply(302, headers={'Location': target}), Reply(body=_DETAIL))
        with pytest.raises(NyaaParseError) as caught:
            list(_local_client(local_server).iter_items(query))
        assert caught.value.site == local_server.url
        assert caught.value.operation == 'search'
        assert caught.value.page == 1
        assert query not in str(caught.value)

    def test_missing_comment_count(self, local_server):
        local_server.script(_REDIRECT, Reply(body=_DETAIL.replace('Comments - 7', 'Comments')))
        with pytest.raises(NyaaParseError) as caught:
            list(_local_client(local_server).iter_items(_DIGEST))
        assert caught.value.resource_id == 42

    def test_missing_magnet_on_hash_hit(self, local_server):
        local_server.script(_REDIRECT, Reply(body=_DETAIL.replace('class="panel-footer"', 'class="unavailable"')))
        with pytest.raises(NyaaParseError) as caught:
            list(_local_client(local_server).iter_items(_DIGEST))
        assert (caught.value.page, caught.value.resource_id) == (1, 42)

    @pytest.mark.parametrize('link', [
        pytest.param('magnet:?xt=urn:btih:' + _DIGEST + '%0A', id='trailing-whitespace'),
        pytest.param('magnet:?xt=urn:btih:' + '0' * 40, id='different-digest'),
        pytest.param('magnet:?dn=urn:btih:' + _DIGEST, id='display-name-only'),
        pytest.param('magnet:?xt=urn:btmh:' + _DIGEST, id='unrelated-topic'),
        pytest.param('magnet:?xt=urn:btih:' + _DIGEST + '&amp;xt=urn:btih:' + '0' * 40, id='conflicting-hashes'),
        pytest.param('https://example.invalid/?xt=urn:btih:' + _DIGEST, id='wrong-scheme'),
    ])
    def test_unverified_magnet_on_hash_hit(self, local_server, link):
        detail = _DETAIL.replace(f'magnet:?xt=urn:btih:{_DIGEST}', link)
        local_server.script(_REDIRECT, Reply(body=detail))
        with pytest.raises(NyaaParseError) as caught:
            list(_local_client(local_server).iter_items(_DIGEST))
        assert (caught.value.page, caught.value.resource_id) == (1, 42)

    def test_encoded_magnet_topic(self, local_server):
        encoded = base64.b32encode(bytes.fromhex(_DIGEST)).decode('ascii')
        link = f'magnet:?xt=urn%3Abtih%3A{encoded}'
        detail = _DETAIL.replace(f'magnet:?xt=urn:btih:{_DIGEST}', link)
        local_server.script(_REDIRECT, Reply(body=detail))
        item, = _local_client(local_server).iter_items(_DIGEST)
        assert item.magnet_url == link


@pytest.mark.unittest
@pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
class TestChangedCategories:
    def test_other_sites_code_and_repeated_changes(self, local_server, client_class):
        # Only Sukebei has 1_5, only Nyaa has 6_2. Never resolve these through the other site's enum.
        code = '1_5' if client_class is NyaaSiClient else '6_2'
        row = _listing(42).body.replace('1_4', code)
        other = _listing(43).body.replace('1_4', '7_1')
        body = row.split('</tbody>')[0] + other.split('<tbody>')[1]
        local_server.script(Reply(body=body))
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            first, second = _local_client(local_server, client_class).iter_items_by_page()
        assert first.category is second.category is None
        assert (first.category_raw, second.category_raw) == (code, '7_1')
        assert [event.message.resource_id for event in seen] == [42, 43]

    def test_unknown_child_on_a_later_page(self, local_server, client_class):
        client = _local_client(local_server, client_class)
        second = _listing(43).body.replace('1_4', '1_999')
        end = Reply(body='<div class="container"><h3>No results found</h3></div>')
        local_server.script(_listing(42), Reply(body=second), _listing(44), end)
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            items = list(client.iter_items())
        assert [item.id for item in items] == [42, 43, 44]
        assert items[1].category is None and items[1].category_raw == '1_999'
        warning, = seen
        assert warning.category is NyaaFormatWarning
        assert (warning.message.page, warning.message.resource_id) == (2, 43)
        assert [parse_qs(urlsplit(p).query)['p'][0] for p in local_server.requests] == ['1', '2', '3', '4']

    @pytest.mark.parametrize('category, quality, style, accepted', [
        ('0_0', '0', 'default', True),
        ('1_0', 'trusted_only', 'success', True),
        ('1_0', 'trusted_only', 'default', False),
        ('1_0', 'no_remakes', 'danger', False),
        ('1_4', '0', 'default', False),
        ('2_0', '0', 'default', False),
    ])
    def test_verified_hash_uses_raw_child(self, local_server, client_class, category, quality, style, accepted):
        body = _DETAIL.replace('1_4', '1_999').replace('panel-success', 'panel-' + style)
        local_server.script(_REDIRECT, Reply(body=body), _listing(777))
        client = _local_client(local_server, client_class)
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            hits = list(client.iter_items(_DIGEST, category=category, filter=quality))
        assert len(local_server.requests) == 2
        if accepted:
            hit, = hits
            assert (hit.id, hit.category, hit.category_raw) == (42, None, '1_999')
            warning, = seen
            assert warning.category is NyaaFormatWarning
            assert (warning.message.operation, warning.message.page, warning.message.resource_id) == ('search', 1, 42)
            assert _DIGEST not in str(warning.message)
        else:
            assert hits == [] and not seen

    def test_category_links_to_this_site(self, local_server, client_class):
        client = _local_client(local_server, client_class)
        for root in ('', '/', './', local_server.url, local_server.url.partition(':')[2] + '/'):
            link = root + '?f=0&amp;c=1%5F4#top'
            local_server.script(Reply(body=_listing(42).body.replace('/?c=1_4', link)))
            item, = client.iter_items_by_page()
            assert item.category_raw == item.category.value == '1_4'

    @pytest.mark.parametrize('code', ['1_4', '7_1'])
    def test_query_only_link_on_detail_stays_on_the_detail_page(self, local_server, client_class, code):
        body = _DETAIL.replace('/?c=1_4', '?c=' + code)
        local_server.script(Reply(body=body), _REDIRECT, Reply(body=body))
        client = _local_client(local_server, client_class)
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            with pytest.raises(NyaaParseError) as direct:
                client.get_resource(42)
            with pytest.raises(NyaaParseError) as search:
                list(client.iter_items(_DIGEST))
        assert (direct.value.resource_id, direct.value.page) == (42, None)
        assert (search.value.resource_id, search.value.page) == (42, 1)

    def test_relative_links_resolve_from_the_final_detail_url(self, local_server, client_class):
        body = _DETAIL.replace('<a href="/?c=1_4">', '<a href="../?c=1_0">Parent</a> - <a href="../?c=1_4">')
        local_server.script(Reply(body=body), _REDIRECT, Reply(body=body))
        client = _local_client(local_server, client_class)
        resource = client.get_resource(42)
        hit, = client.iter_items(_DIGEST)
        assert resource.category_raw == hit.category_raw == '1_4'
        assert hit.category is resource.category
        assert [urlsplit(r).path for r in local_server.requests] == ['/view/42', '/', '/view/42']

    def test_parent_navigation_also_needs_to_point_to_search(self, local_server, client_class):
        body = _DETAIL.replace('<a href="/?c=1_4">', '<a href="?c=1_0">Parent</a> - <a href="/?c=1_4">')
        local_server.script(Reply(body=body))
        with pytest.raises(NyaaParseError):
            _local_client(local_server, client_class).get_resource(42)

    @pytest.mark.parametrize('link', [
        '/?c=', '/?c=not-a-code', '/?c=1', '/?c=1_2_3', '/?c=-1_4', '/?c=1_４', '/?c=1_4%0A',
        '/?c=1_0', '/?c=0_0', '/?c=1_4&amp;c=2_2', '/?c=7_1&amp;c=', '/#?c=1_4',
        pytest.param('/?c=1_4">Raw</a><a href="/?c=2_2', id='two-children'),
        pytest.param('https://other.invalid/?c=1_4', id='other-site'),
        pytest.param('http:/?c=1_4', id='missing-host'),
        pytest.param('/view/43?c=7_1', id='not-a-category-link'),
        pytest.param('https://[bad/?c=1_4', id='malformed-address'),
    ])
    def test_missing_or_conflicting_identity(self, local_server, client_class, link):
        listing = _listing(42).body.replace('/?c=1_4', link)
        detail = _DETAIL.replace('/?c=1_4', link)
        local_server.script(Reply(body=listing), Reply(body=detail), _REDIRECT, Reply(body=detail))
        client = _local_client(local_server, client_class)
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            with pytest.raises(NyaaParseError) as caught:
                list(client.iter_items_by_page(page=3))
            assert (caught.value.page, caught.value.resource_id) == (3, 42)
            with pytest.raises(NyaaParseError) as caught:
                client.get_resource(42)
            assert (caught.value.operation, caught.value.resource_id) == ('get_resource', 42)
            with pytest.raises(NyaaParseError) as caught:
                list(client.iter_items(_DIGEST))
            assert (caught.value.operation, caught.value.page, caught.value.resource_id) == ('search', 1, 42)

    def test_duplicate_category_field(self, local_server, client_class):
        duplicate = '<div class="col-md-1">Category:</div><div class="col-md-5"><a href="/?c=2_2">Other</a></div>'
        body = _DETAIL.replace('<div class="row">', '<div class="row">' + duplicate)
        local_server.script(Reply(body=body))
        with pytest.raises(NyaaParseError):
            _local_client(local_server, client_class).get_resource(42)

    def test_bad_identity_takes_priority_over_recovery(self, local_server, client_class):
        body = _DETAIL.replace('1_4', '7_1').replace('urn:btih:' + _DIGEST, 'urn:btih:' + '0' * 40)
        local_server.script(_REDIRECT, Reply(body=body))
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            with pytest.raises(NyaaParseError, match='magnet'):
                list(_local_client(local_server, client_class).iter_items(_DIGEST))


@pytest.mark.unittest
def test_original_result_constructors(local_server):
    local_server.script(_listing(42), Reply(body=_DETAIL))
    client = _local_client(local_server)
    listed, = client.iter_items_by_page()
    resource = client.get_resource(42)
    magnet = f'magnet:?xt=urn:btih:{_DIGEST}'
    legacy_row = ListItem(42, NyaaCategory.ANIME_RAW, 0, 'A title', local_server.url + '/view/42',
                          None, magnet, '10 MiB', 1676778484, 4, 2, 12, False, False, False)
    legacy_detail = ResourceItem(42, NyaaCategory.ANIME_RAW, 'A title', 'None', None, magnet, '10 MiB',
                                 1676778484, 4, 2, 12, True, False, False, _DIGEST, 'Anonymous', None,
                                 'Description', None)
    assert legacy_detail.file_list_unavailable_reason is None
    assert resource.file_list_unavailable_reason == 'unavailable'
    for item, legacy in [(listed, legacy_row), (resource, legacy_detail)]:
        fields = asdict(item)
        assert fields.pop('category_raw') == '1_4'
        assert legacy.category is NyaaCategory.ANIME_RAW
        assert legacy.category_raw is None
        if isinstance(item, ResourceItem):
            assert fields.pop('file_list_unavailable_reason') == 'unavailable'
            assert replace(legacy, category_raw='1_4', file_list_unavailable_reason='unavailable') == item
        else:
            assert replace(legacy, category_raw='1_4') == item
        assert type(item)(**fields) == legacy
