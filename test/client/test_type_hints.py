"""Public annotations must also resolve on the oldest supported Python."""

from datetime import datetime
from inspect import signature
from typing import Iterator, List, Optional, Sequence, Tuple, Union, get_type_hints

import pytest

from pynyaasi.client import Directory, DirectoryTreeNode, File, ListItem, Order, ResourceItem, SortBy
from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import unix_timestamp_to_datetime


@pytest.mark.unittest
@pytest.mark.parametrize('client', [NyaaSiClient, SukebeiClient])
def test_client_signatures(client):
    assert get_type_hints(client.__init__)['timeout'] == Optional[Union[float, Tuple[float, float]]]
    assert get_type_hints(client.get_resource)['return'] is ResourceItem
    for method, page in [(client.iter_items, 'from_page'), (client.iter_items_by_page, 'page')]:
        hints = get_type_hints(method)
        assert hints[page] is int
        assert hints['filter'] == hints['category'] == Union[str, type(...)]
        assert hints['sort_by'] == Optional[Union[SortBy, str]]
        assert hints['order'] == Union[Order, str]
        assert hints['return'] == Iterator[ListItem]


@pytest.mark.unittest
def test_upload_times():
    assert get_type_hints(unix_timestamp_to_datetime)['return'] is datetime
    for item in ListItem, ResourceItem:
        assert get_type_hints(item.datetime.fget)['return'] is datetime
        assert get_type_hints(item.datetime_utc.fget)['return'] is datetime


@pytest.mark.unittest
@pytest.mark.parametrize('node, parameters', [
    (DirectoryTreeNode, ('name', 'is_folder')),
    (Directory, ('name', 'children')),
    (File, ('name', 'size_raw')),
])
def test_directory_constructors(node, parameters):
    assert tuple(signature(node).parameters) == parameters


@pytest.mark.unittest
def test_directory_sequence():
    assert get_type_hints(Directory.__init__)['children'] == Sequence[DirectoryTreeNode]
    assert get_type_hints(DirectoryTreeNode.__getitem__)['return'] == Union[DirectoryTreeNode, List[DirectoryTreeNode]]
    child = File('child.txt', '1 Byte')
    tree = Directory('root', (child,))
    assert isinstance(tree, Sequence)
    assert tree[-1] is child
    assert tree[:] == list(tree) == [child]
