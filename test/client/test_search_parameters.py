from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from pynyaasi.client import Order, SortBy
from pynyaasi.nyaasi import CategoryType as NyaaCategory, FilterType as NyaaFilter, NyaaSiClient
from pynyaasi.sukebei import CategoryType as SukebeiCategory, FilterType as SukebeiFilter, SukebeiClient
from test.testings.local_server import Reply


def _search_client(local_server, client_class):
    class Client(client_class):
        __endpoint__ = local_server.url

    local_server.script(Reply(body='<html><body><div class="container"><h3>No results found</h3></div></body></html>'))
    return Client()


@pytest.mark.unittest
class TestSearchParameters:
    @pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
    @pytest.mark.parametrize('method', ['iter_items_by_page', 'iter_items'])
    def test_explicit_defaults_and_positional_page(self, local_server, client_class, method):
        client = _search_client(local_server, client_class)
        rows = getattr(client, method)('demo', ..., ..., None, Order.DESC, 3)
        assert local_server.requests == []
        assert list(rows) == []
        path, = local_server.requests
        assert parse_qs(urlsplit(path).query) == {'q': ['demo'], 'p': ['3'], 'c': ['0_0'], 'f': ['0']}

    @pytest.mark.parametrize('client_class, category', [
        (NyaaSiClient, SukebeiCategory.ART_MANGA),
        (SukebeiClient, NyaaCategory.ANIME_RAW),
    ])
    @pytest.mark.parametrize('method', ['iter_items_by_page', 'iter_items'])
    def test_reject_other_site_category(self, local_server, client_class, category, method):
        client = _search_client(local_server, client_class)
        items = getattr(client, method)('fire force', category=category)
        with pytest.raises(TypeError):
            list(items)
        assert local_server.requests == []

    @pytest.mark.parametrize('client_class, options', [
        (NyaaSiClient, dict(filter=SukebeiFilter.TRUSTED_ONLY)),
        (SukebeiClient, dict(filter=NyaaFilter.NO_REMAKES)),
        (NyaaSiClient, dict(category=NyaaFilter.NO_FILTER)),
        (SukebeiClient, dict(filter=SukebeiCategory.ART)),
        (NyaaSiClient, dict(sort_by=Order.ASC)),
        (SukebeiClient, dict(sort_by=SortBy.DATE, order=SortBy.SIZE)),
        (NyaaSiClient, dict(category=SimpleNamespace(value='1_4'))),
    ])
    def test_reject_wrong_option_type(self, local_server, client_class, options):
        client = _search_client(local_server, client_class)
        with pytest.raises(TypeError):
            list(client.iter_items_by_page(**options))
        assert local_server.requests == []

    def test_unknown_name(self, local_server):
        client = _search_client(local_server, NyaaSiClient)
        with pytest.raises(ValueError):
            list(client.iter_items(category='art manga'))
        assert local_server.requests == []

    @pytest.mark.parametrize('client_class, category, name, trusted', [
        (NyaaSiClient, NyaaCategory.ANIME_RAW, 'Anime Raw', NyaaFilter.TRUSTED_ONLY),
        (SukebeiClient, SukebeiCategory.ART_MANGA, 'Art Manga', SukebeiFilter.TRUSTED_ONLY),
    ])
    def test_members_names_and_codes(self, local_server, client_class, category, name, trusted):
        client = _search_client(local_server, client_class)
        for options in [
            dict(category=category, filter=trusted, sort_by=SortBy.DATE, order=Order.ASC),
            dict(category=name, filter='trusted-only', sort_by='Date', order='ASC'),
            dict(category='1_4', filter='2', sort_by='id', order='asc'),
        ]:
            assert list(client.iter_items_by_page('fire force', **options)) == []

        expected = {'q': ['fire force'], 'p': ['1'], 'c': ['1_4'], 'f': ['2'], 's': ['id'], 'o': ['asc']}
        assert [parse_qs(urlsplit(path).query) for path in local_server.requests] == [expected] * 3

    def test_defaults_ignore_order_without_sort_key(self, local_server):
        client = _search_client(local_server, NyaaSiClient)
        assert list(client.iter_items('fire force', order=SortBy.DATE)) == []
        path, = local_server.requests
        assert parse_qs(urlsplit(path).query) == {'q': ['fire force'], 'p': ['1'], 'c': ['0_0'], 'f': ['0']}
