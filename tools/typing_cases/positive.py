"""Check inferred result types without executing the client calls."""

from datetime import datetime
from enum import Enum
from typing import Iterator, Literal, assert_type

from pynyaasi.client import Directory, DirectoryTreeNode, File, ListItem, Order, ResourceItem, SizeProxy, SortBy
from pynyaasi.nyaasi import CategoryType, FilterType, NyaaSiClient
from pynyaasi.sukebei import CategoryType as SukebeiCategory, FilterType as SukebeiFilter, SukebeiClient
from pynyaasi.utils import unix_timestamp_to_datetime


def _read() -> None:
    n = NyaaSiClient(timeout=(3, 14))
    s = SukebeiClient(timeout=None)
    assert_type(n.timeout, float | tuple[float, float] | None)
    assert_type(s.timeout, float | tuple[float, float] | None)
    assert_type(NyaaSiClient(None, 5), NyaaSiClient)
    assert_type(SukebeiClient(timeout=0.5), SukebeiClient)
    assert_type(n.iter_items_by_page(filter=FilterType.NO_FILTER, category=CategoryType.ANIME_RAW), Iterator[ListItem])
    assert_type(s.iter_items_by_page(filter=SukebeiFilter.NO_FILTER, category=SukebeiCategory.ART_MANGA),
                Iterator[ListItem])
    assert_type(n.iter_items(sort_by=SortBy.DATE, order=Order.ASC), Iterator[ListItem])
    assert_type(s.iter_items('x', filter='0', category='1_4', from_page=1), Iterator[ListItem])
    assert_type(n.iter_items_by_page('', ..., ..., None, 'desc', 1), Iterator[ListItem])
    assert_type(s.iter_items(category=..., filter=..., sort_by='id'), Iterator[ListItem])

    row = next(n.iter_items())
    detail = s.get_resource(1)
    assert_type(next(s.iter_items()), ListItem)
    assert_type(n.get_resource(1), ResourceItem)
    assert_type(row, ListItem)
    assert_type(detail, ResourceItem)
    assert_type(row.id, int)
    assert_type(detail.id, int)
    assert_type(row.timestamp, int)
    assert_type(detail.timestamp, int)
    assert_type(row.datetime, datetime)
    assert_type(detail.datetime, datetime)
    assert_type(row.datetime_utc, datetime)
    assert_type(detail.datetime_utc, datetime)
    assert_type(row.time, str)
    assert_type(detail.time, str)
    assert_type(unix_timestamp_to_datetime(row.timestamp), datetime)
    assert_type(unix_timestamp_to_datetime(0.125), datetime)
    assert_type(row.size, SizeProxy)
    assert_type(row.size.bytes, int)
    assert_type(detail.size, SizeProxy)
    assert_type(detail.size.bytes, int)

    assert_type(row.comments, int | None)
    assert_type(row.seeders, int | None)
    assert_type(row.leechers, int | None)
    assert_type(row.downloads, int | None)
    assert_type(detail.seeders, int | None)
    assert_type(detail.leechers, int | None)
    assert_type(detail.downloads, int | None)
    if row.seeders is not None:
        assert_type(row.seeders + 1, int)
    assert_type(row.category, Enum | None)
    assert_type(detail.category, Enum | None)
    assert_type(row.category_raw, str | None)
    assert_type(detail.category_raw, str | None)
    if detail.category is not None:
        assert_type(detail.category.name, str)
    if isinstance(row.category, CategoryType):
        assert_type(row.category, CategoryType)

    assert_type(row.magnet_url, str)
    assert_type(row.torrent_download_url, str | None)
    assert_type(detail.magnet_url, str | None)
    assert_type(detail.torrent_download_url, str | None)
    assert_type(detail.submitter_url, str | None)
    assert_type(detail.information, str | None)
    assert_type(detail.description_md, str | None)
    if detail.information is not None:
        assert_type(detail.information.upper(), str)
    assert_type(detail.file_list_unavailable_reason, Literal['unavailable', 'too_many_files'] | None)
    assert_type(detail.directory_tree, DirectoryTreeNode | None)
    if detail.directory_tree is not None:
        tree = detail.directory_tree
        assert_type(tree.name, str)
        assert_type(tree[0], DirectoryTreeNode)
        assert_type(tree[:], list[DirectoryTreeNode])
        for child in tree:
            assert_type(child, DirectoryTreeNode)
    files = [File('readme.txt', '1 Byte')]
    assert_type(Directory('demo', files), Directory)
    assert_type(Directory('demo', tuple(files)), Directory)
