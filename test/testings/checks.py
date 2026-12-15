"""Check types and relationships across replay and live results.

A search's matches and counts can change between requests. The observations
module checks their values against each original response, while these
helpers check ranges, sort order, category membership and file sizes.
"""
import re
import time
import warnings
from datetime import datetime, timezone
from typing import List

from pynyaasi.client import NyaaFormatWarning, SortBy, Order
from test.testings.observations import check_detail, check_listing, magnet_hashes

_EARLIEST_TIMESTAMP = 946684800  # 2000-01-01T00:00:00Z

_SORT_KEY = {
    SortBy.COMMENTS: lambda item: item.comments,
    SortBy.SIZE: lambda item: item.size.bytes,
    SortBy.DATE: lambda item: item.id,
    SortBy.SEEDERS: lambda item: item.seeders,
    SortBy.LEECHERS: lambda item: item.leechers,
    SortBy.DOWNLOADS: lambda item: item.downloads,
}


def format_changes(records):
    """Return the exact client warnings from a pytest.warns block.

    Pytest also records unrelated warnings before re-emitting them. In
    particular, older HTTP dependencies can emit ImportWarning on a request.
    """
    changes = [w.message for w in records if issubclass(w.category, NyaaFormatWarning)]
    for change in changes:
        assert type(change) is NyaaFormatWarning
    return changes


def _check_upload_time(item):
    # Sukebei has old torrents which carry 2000-01-01 as their date.
    assert _EARLIEST_TIMESTAMP <= item.timestamp < time.time() + 86400, item.timestamp
    with warnings.catch_warnings():
        warnings.simplefilter('error', DeprecationWarning)
        value = item.datetime
        utc = item.datetime_utc
        text = item.time
    assert value.utcoffset() is not None
    assert value.timestamp() == item.timestamp
    assert utc.tzinfo is timezone.utc
    assert utc.timestamp() == item.timestamp
    assert utc == value.astimezone(timezone.utc)
    assert text == value.isoformat()
    assert datetime.fromisoformat(text).timestamp() == item.timestamp


def _check_counts(*values):
    """The unmodified recordings and weekly controls should still supply measurements."""
    for value in values:
        assert isinstance(value, int) and value >= 0, values


def check_list_item(item, endpoint: str, category_class):
    assert isinstance(item.id, int) and item.id > 0, item
    assert isinstance(item.category, category_class), item.category
    assert item.category_raw == item.category.value
    assert item.url == f'{endpoint}/view/{item.id}'
    # torrents without a .torrent file (magnet only) have no download link
    assert item.torrent_download_url in (None, f'{endpoint}/download/{item.id}.torrent'), item.torrent_download_url
    assert item.magnet_url.lower().startswith('magnet:?') and magnet_hashes(item.magnet_url)
    assert item.title
    _check_upload_time(item)
    assert item.size >= '0 Bytes'
    assert item.size.bytes == int(item.size) >= 0
    _check_counts(item.comments, item.seeders, item.leechers, item.downloads)
    assert isinstance(item.is_trusted, bool) and isinstance(item.is_remake, bool) and isinstance(item.is_hidden, bool)


def check_list(items: List, endpoint: str, category_class, responses, *, limit=None):
    trace = check_listing(items, endpoint, responses, limit=limit)
    for item in items:
        check_list_item(item, endpoint, category_class)
    return trace


def check_size_order(items: List):
    """Sort a page locally and compare its endpoints even when displayed sizes tie."""
    ordered = sorted(items, key=lambda item: item.size)
    assert all(left.size <= right.size_raw for left, right in zip(ordered, ordered[1:]))
    assert min(items, key=lambda item: item.size) is ordered[0]
    assert max(items, key=lambda item: item.size).size == ordered[-1].size


def _file_total(node):
    """Add displayed file sizes without rounding a second time at each folder."""
    if node.is_folder:
        return sum(_file_total(child) for child in node)
    return int(node.size)


def check_resource(resource, endpoint: str, category_class, responses):
    response, = responses
    check_detail(resource, endpoint, response)
    assert isinstance(resource.category, category_class), resource.category
    assert resource.category_raw == resource.category.value
    assert resource.title
    assert re.fullmatch(r'[0-9a-fA-F]{40}', resource.info_hash), resource.info_hash
    if resource.torrent_download_url is not None:
        assert resource.torrent_download_url == f'{endpoint}/download/{resource.id}.torrent'
    _check_upload_time(resource)
    assert resource.submitter
    _check_counts(resource.seeders, resource.leechers, resource.downloads)
    assert resource.size >= '0 Bytes'
    assert resource.size.bytes == int(resource.size) >= 0

    tree = resource.directory_tree
    if tree is None:
        assert resource.file_list_unavailable_reason in ('unavailable', 'too_many_files')
    else:
        assert resource.file_list_unavailable_reason is None
        # the sizes on the site are rounded, so the sum of the files is only close to the size of the torrent
        total, expected = _file_total(tree), resource.size.bytes
        assert abs(total - expected) <= max(expected * 0.06, 2048), (total, expected)


def check_sorted(items: List, sort_by: SortBy, order: Order):
    values = [_SORT_KEY[sort_by](item) for item in items]
    assert None not in values, (sort_by, values)
    descending = order == Order.DESC
    if sort_by == SortBy.SIZE:
        # sizes are shown rounded to 0.1 of their unit
        pairs = zip(values, values[1:])
        assert all((a >= b * 0.95) if descending else (a <= b * 1.05) for a, b in pairs), values
    else:
        assert values == sorted(values, reverse=descending), values


def check_category(items: List, category):
    """A sub category returns exactly its own torrents, a main category (``X_0``) all the torrents below it."""
    main = category.value.split('_')[0]
    for item in items:
        if category.value == '0_0':
            continue
        if category.value.endswith('_0'):
            assert item.category.value.split('_')[0] == main, (category, item.category)
        else:
            assert item.category == category, (category, item.category)
