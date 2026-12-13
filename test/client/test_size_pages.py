"""Check local size ordering on pages with mixed units and repeated sizes."""
from decimal import Decimal

import pytest

from pynyaasi.client import Order, SortBy
from pynyaasi.nyaasi import CategoryType as NyaaCategory, NyaaSiClient
from pynyaasi.sukebei import CategoryType as SukebeiCategory, SukebeiClient
from test.testings.checks import check_size_order

_UNITS = {'Byte': 1, 'Bytes': 1, 'KiB': 2 ** 10, 'MiB': 2 ** 20, 'GiB': 2 ** 30, 'TiB': 2 ** 40}


def _displayed_bytes(item):
    number, unit = item.size_raw.split()
    return round(Decimal(number) * _UNITS[unit])


def _check_page(client_class, **options):
    items = list(client_class().iter_items_by_page(**options))
    assert items
    check_size_order(items)
    expected = sorted(items, key=_displayed_bytes)
    actual = sorted(items, key=lambda item: item.size)
    assert [item.id for item in actual] == [item.id for item in expected]


@pytest.mark.unittest
class TestSizePages:
    @pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
    @pytest.mark.parametrize('options', [
        pytest.param({}, id='latest'),
        pytest.param(dict(sort_by=SortBy.SIZE), id='largest'),
        pytest.param(dict(sort_by=SortBy.SIZE, order=Order.ASC), id='smallest'),
        pytest.param(dict(sort_by=SortBy.SIZE, order=Order.ASC, page=2), id='smallest-next'),
    ])
    def test_browse(self, client_class, options):
        _check_page(client_class, **options)

    @pytest.mark.parametrize('client_class, category', [
        (NyaaSiClient, NyaaCategory.SOFTWARE_GAMES),
        (SukebeiClient, SukebeiCategory.ART_GAMES),
    ])
    @pytest.mark.parametrize('sort_by', [SortBy.SEEDERS, SortBy.SIZE])
    def test_category(self, client_class, category, sort_by):
        _check_page(client_class, category=category, sort_by=sort_by)

    @pytest.mark.parametrize('client_class, category, query', [
        (NyaaSiClient, NyaaCategory.SOFTWARE, 'linux'),
        (NyaaSiClient, NyaaCategory.SOFTWARE, 'portable'),
        (NyaaSiClient, NyaaCategory.SOFTWARE_APPS, ''),
        (SukebeiClient, SukebeiCategory.ART_GAMES, 'unpacked'),
    ])
    def test_by_downloads(self, client_class, category, query):
        _check_page(client_class, category=category, query=query, sort_by=SortBy.DOWNLOADS)

    @pytest.mark.parametrize('page', [10, 50, 99])
    def test_stable_ties_on_later_pages(self, page):
        _check_page(SukebeiClient, page=page, sort_by=SortBy.SIZE, order=Order.ASC)
