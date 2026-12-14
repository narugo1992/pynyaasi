"""Exercise changes to recorded category links without changing the sites or the cassettes."""
import pickle
import warnings
from dataclasses import replace

import pytest
from lxml import html
from vcr.cassette import Cassette

from pynyaasi.client import NyaaFormatWarning, NyaaParseError
from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from test.testings.cassette import cassette_path, make_vcr
from test.testings.local_server import Reply


def _body(recording, name):
    # Read fixed inputs only. The changed HTML only goes to the loopback server, even in live mode.
    response, = Cassette.load(path=cassette_path(f'{recording}::{name}')).responses
    return response['body']['string'].decode('utf-8')


@pytest.mark.unittest
@pytest.mark.parametrize('client_class, recording, resource_id', [
    pytest.param(NyaaSiClient, 'test/nyaasi/test_client.py::TestNyaasiClient', 1174590, id='nyaa'),
    pytest.param(SukebeiClient, 'test/sukebei/test_client.py::TestSukebeiClient', 3981804, id='sukebei'),
])
class TestRecordedCategories:
    @pytest.fixture
    def client(self, local_server, client_class):
        class Client(client_class):
            __endpoint__ = local_server.url

        return Client()

    def test_new_category_keeps_the_whole_page(self, local_server, client, recording, resource_id):
        body = _body(recording, 'test_iter_items_by_page')
        local_server.script(Reply(body=body))
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            expected = list(client.iter_items_by_page())
            assert len(expected) == 75
            assert not seen
            document = html.fromstring(body)
            link, = document.xpath('//table[contains(@class, "torrent-list")]/tbody/tr[2]/td[1]/a')
            link.set('href', '/?c=7_1')
            local_server.script(Reply(body=html.tostring(document, encoding='unicode')))
            actual = list(client.iter_items_by_page())

        assert len(local_server.requests) == 1
        assert all(row.category_raw == row.category.value for row in expected)
        expected[1] = replace(expected[1], category=None, category_raw='7_1')
        assert actual == expected
        warning, = seen
        assert warning.category is NyaaFormatWarning
        detail = warning.message
        assert (detail.site, detail.operation, detail.field) == (local_server.url, 'search', 'category')
        assert (detail.page, detail.resource_id) == (1, actual[1].id)

        local_server.script(Reply(body=html.tostring(document, encoding='unicode')))
        rows = client.iter_items('private query')
        assert not local_server.requests
        with warnings.catch_warnings():
            warnings.simplefilter('error', NyaaFormatWarning)
            assert next(rows) == expected[0]
            with pytest.raises(NyaaFormatWarning) as caught:
                next(rows)
        assert caught.value.resource_id == actual[1].id
        assert 'private query' not in str(caught.value)
        assert actual[1].title not in str(caught.value)
        assert len(local_server.requests) == 1

    def test_new_category_on_detail(self, local_server, client, recording, resource_id):
        body = _body(recording, 'test_get_resource_1')
        local_server.script(Reply(body=body))
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            expected = client.get_resource(resource_id)
            assert not seen
            document = html.fromstring(body)
            parent, leaf = document.xpath('//div[text()="Category:"]/following-sibling::div[1]/a')
            leaf.set('href', '/?c=7_1')
            local_server.script(Reply(body=html.tostring(document, encoding='unicode')))
            actual = client.get_resource(resource_id)

        assert local_server.requests == [f'/view/{resource_id}']
        assert expected.category_raw == expected.category.value
        assert actual == replace(expected, category=None, category_raw='7_1')
        warning, = seen
        assert warning.category is NyaaFormatWarning
        detail = pickle.loads(pickle.dumps(warning.message))
        assert (detail.site, detail.operation, detail.field) == (local_server.url, 'get_resource', 'category')
        assert (detail.page, detail.resource_id) == (None, resource_id)
        assert str(resource_id) in str(detail)
        assert actual.title not in str(detail)

        # A parent navigation link cannot identify the resource on its own.
        parent.getparent().remove(leaf)
        local_server.script(Reply(body=html.tostring(document, encoding='unicode')))
        with pytest.raises(NyaaParseError):
            client.get_resource(resource_id)

    # Replay the original HTTPS request without inheriting a proxy, including in live runs.
    @pytest.mark.parametrize('nyaa_record_mode', ['none'])
    @pytest.mark.parametrize('target, accepted', [
        ('https://{host}:443/', True), ('//{host}:443/', True), ('//{host}:444/', False),
        ('//{host}:invalid/', False), ('//other@{host}/', False),
    ])
    def test_detail_category_origin(self, client_class, recording, resource_id, target, accepted):
        # Use the recorded HTTPS origin to distinguish an explicit default port from another site.
        path = cassette_path(f'{recording}::test_get_resource_1')
        with make_vcr('none').use_cassette(path) as tape:
            body = tape.responses[0]['body']
            document = html.fromstring(body['string'].decode('utf-8'))
            _, link = document.xpath('//div[text()="Category:"]/following-sibling::div[1]/a')
            root = target.format(host=tape.requests[0].host)
            link.set('href', root + link.get('href')[1:])
            body['string'] = html.tostring(document, encoding='utf-8')
            if accepted:
                item = client_class().get_resource(resource_id)
                assert item.category_raw == item.category.value
            else:
                with pytest.raises(NyaaParseError):
                    client_class().get_resource(resource_id)
            assert tape.play_count == 1
