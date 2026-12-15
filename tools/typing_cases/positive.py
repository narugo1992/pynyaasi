"""Check inferred result types without executing the client calls."""

from datetime import datetime
from typing import Iterator, Literal, assert_type

from pynyaasi.client import DirectoryTreeNode, ListItem, ResourceItem, SizeProxy, SortBy, Order
from pynyaasi.nyaasi import NyaaSiClient, CategoryType
from pynyaasi.sukebei import SukebeiClient, CategoryType as SukebeiCategory


def _read() -> None:
    n = NyaaSiClient(timeout=(3, 14))
    s = SukebeiClient(timeout=None)
    assert_type(n.iter_items_by_page(category=CategoryType.ANIME_RAW), Iterator[ListItem])
    assert_type(s.iter_items_by_page(category=SukebeiCategory.ART_MANGA), Iterator[ListItem])
    assert_type(n.iter_items(sort_by=SortBy.DATE, order=Order.ASC), Iterator[ListItem])
    assert_type(s.iter_items("x", filter="0", category="1_4"), Iterator[ListItem])
    a = next(n.iter_items())
    b = s.get_resource(1)
    assert_type(next(s.iter_items()), ListItem)
    assert_type(n.get_resource(1), ResourceItem)
    assert_type(a, ListItem)
    assert_type(b, ResourceItem)
    assert_type(a.datetime_utc, datetime)
    assert_type(b.datetime_utc, datetime)
    assert_type(a.comments, int | None)
    assert_type(a.downloads, int | None)
    assert_type(b.seeders, int | None)
    assert_type(a.category_raw, str | None)
    assert_type(b.category_raw, str | None)
    assert_type(a.magnet_url, str)
    assert_type(b.magnet_url, str | None)
    assert_type(b.torrent_download_url, str | None)
    assert_type(b.information, str | None)
    assert_type(b.description_md, str | None)
    assert_type(b.directory_tree, DirectoryTreeNode | None)
    assert_type(b.file_list_unavailable_reason, Literal['unavailable', 'too_many_files'] | None)
    assert_type(a.size, SizeProxy)
    assert_type(a.size.bytes, int)
    if a.seeders is not None:
        assert_type(a.seeders + 1, int)
    if a.category is not None:
        assert_type(a.category.name, str)
    if isinstance(a.category, CategoryType):
        assert_type(a.category, CategoryType)
    if b.directory_tree is not None:
        assert_type(b.directory_tree.name, str)
    if b.information is not None:
        assert_type(b.information.upper(), str)
