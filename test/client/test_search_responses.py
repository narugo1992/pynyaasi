import base64
from itertools import islice
from urllib.parse import urlsplit

import pytest
import requests

from pynyaasi.client import ListItem, NyaaParseError
from pynyaasi.nyaasi import CategoryType as NyaaCategory, NyaaSiClient, NYAASI_ENDPOINT
from pynyaasi.sukebei import CategoryType as SukebeiCategory, SukebeiClient, SUKEBEI_ENDPOINT
from pynyaasi.utils import create_session
from test.testings.checks import check_list_item
from test.testings.local_server import Reply

_DIGEST = '6869cfa3a7c03e41d7004205deca7e6bf62630c6'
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
<div class="panel"><h3 class="panel-title">File list is not available for this torrent.</h3></div>
<div class="panel" id="comments"><h3 class="panel-title">Comments - 7</h3></div>
</div></body></html>"""


def _listing(item_id):
    return Reply(body=f"""<html><body><div class="container">
    <table class="torrent-list"><thead><tr><th>Category</th><th>Name</th></tr></thead><tbody>
    <tr><td><a href="/?c=1_4">Raw</a></td><td><a href="/view/{item_id}" title="A title">A title</a></td>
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
        for body in [
            '<html><body><div class="container"><h3>No results found</h3></div></body></html>',
            '<table class="torrent-list"><thead><tr><th>Name</th></tr></thead><tbody></tbody></table>',
        ]:
            local_server.script(Reply(body=body))
            assert list(client.iter_items('nothing here')) == []
            assert len(local_server.requests) == 1

    def test_unrecognised_page(self, local_server, client_class):
        client = _local_client(local_server, client_class)
        local_server.script(Reply(body='<html><body>Maintenance</body></html>'))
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
        pytest.param(_listing(42).body.replace('torrent-list', 'search-results'), id='renamed-table'),
        pytest.param(_listing(42).body.replace('tbody', 'tfoot'), id='missing-body'),
        pytest.param('<table class="torrent-list"><tbody></tbody></table>', id='missing-header'),
        pytest.param(_listing(42).body.replace('/view/42', '/view/oops'), id='missing-id'),
        pytest.param(_listing(42).body.replace('data-timestamp', 'data-date'), id='missing-date'),
        pytest.param(_listing(42).body.replace('?c=', '?category='), id='missing-category'),
        pytest.param(_listing(42).body.replace('<td>12</td>', ''), id='missing-count'),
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
        pytest.param(_DETAIL.replace('>12</div>', '>?</div>'), id='unreadable-count'),
        pytest.param(_DETAIL.replace('File list is not available for this torrent.</h3>',
                                     'File list</h3><div class="panel-body"><ul><li>unknown</li></ul></div>'),
                     id='unrecognised-file'),
    ])
    def test_incomplete_detail(self, local_server, body):
        local_server.script(Reply(body=body))
        with pytest.raises(NyaaParseError) as caught:
            _local_client(local_server).get_resource(42)
        assert caught.value.resource_id == 42
        assert caught.value.operation == 'get_resource'


@pytest.mark.unittest
class TestHashSearch:
    @pytest.mark.parametrize('client_class, endpoint, digest, expected_id, category, title, timestamp, size', [
        pytest.param(NyaaSiClient, NYAASI_ENDPOINT, _DIGEST,
                     1639366, NyaaCategory.ANIME_RAW, '[AI-Raws] 炎炎ノ消防隊 / Fire Force S1 BDRip 1080p MKV',
                     1676778484, '20.6 GiB', id='nyaa'),
        pytest.param(SukebeiClient, SUKEBEI_ENDPOINT, '30f5d735857b5e38c0bc05cf93c02e5da95a7504',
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
