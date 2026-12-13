import pytest

from pynyaasi.client import Directory, File, SizeProxy
from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient


def _check_size(size, expected):
    assert size.bytes == int(size) == expected
    assert size == SizeProxy(f'{expected} Bytes')
    assert expected <= size <= expected
    assert size < '1 KiB'


@pytest.mark.unittest
class TestSmallSizes:
    @pytest.mark.parametrize('text, expected', [
        ('1 Byte', 1),
        ('105 Bytes', 105),
        ('2.9 KiB', 2970),
        ('936.4 MiB', 981886566),
        ('3.4 GiB', 3650722202),
        ('11.8 GiB', 12670153523),
        ('18.0 GiB', 19327352832),
        ('9.1 TiB', 10005555812762),
        ('18.1 TiB', 19901160462746),
    ])
    def test_displayed_sizes(self, text, expected):
        size = SizeProxy(text)
        assert expected <= size <= expected
        assert size == SizeProxy(f'{expected} Bytes')
        assert size.bytes == int(size) == expected

    @pytest.mark.parametrize('text', ['0 Bytes', '0.0 Bit', '0.0 b'])
    def test_zero(self, text):
        _check_size(SizeProxy(text), 0)

    @pytest.mark.parametrize('count', [
        1, 14, 22, 414, 433, 440, 455, 457, 459, 493, 504, 506, 598, 631, 961, 1023,
    ])
    def test_file_and_folder_labels(self, count):
        # Files use integer byte labels. The folder formatter has used both unit spellings.
        for text in (f'{count} Bytes', f'{count}.0 Byte', f'{count}.0 B'):
            size = SizeProxy(text)
            _check_size(size, count)
            assert size.raw == repr(size) == text
            assert SizeProxy('1 KiB') > text

    def test_directory_boundary(self):
        empty = Directory('empty', [])
        single = Directory('one', [File('a', '1 Byte')])
        small = Directory('small', [File('b', '1023 Bytes')])
        _check_size(empty.size, 0)
        _check_size(single.size, 1)
        _check_size(small.size, 1023)
        parent = Directory('parent', [single, small])
        assert parent.size == SizeProxy('1 KiB')
        assert parent.size.bytes == int(parent.size) == 1024


@pytest.mark.unittest
class TestSmallFolderPages:
    @pytest.mark.parametrize('resource_id, expected', [
        (1810276, 22),
        (1810283, 440),
        (1810294, 14),
    ])
    def test_nested_folders(self, resource_id, expected):
        tree = NyaaSiClient().get_resource(resource_id).directory_tree
        user = tree[4]
        cache, sdmc = user[0], user[4]
        game_list = cache[0]
        assert len(cache) == len(game_list) == len(sdmc) == 1
        assert game_list[0].size.raw == f'{expected} Bytes'
        assert sdmc[0].size.raw == '0 Bytes'
        _check_size(game_list.size, expected)
        _check_size(cache.size, expected)
        _check_size(sdmc.size, 0)
        assert min(user, key=lambda node: node.size) is sdmc
        assert sorted(user, key=lambda node: node.size)[:2] == [sdmc, cache]

    def test_single_and_multiple_files(self):
        tree = SukebeiClient().get_resource(4098909).directory_tree
        # Two different pairs of files total 961 bytes.
        cases = [
            (162, [506, 455], 961),
            (281, [598], 598),
            (682, [414], 414),
            (793, [493], 493),
            (808, [433], 433),
            (948, [459], 459),
            (997, [504, 457], 961),
            (998, [631], 631),
        ]
        for index, files, expected in cases:
            folder = tree[index]
            assert [child.size.raw for child in folder] == [f'{n} Bytes' for n in files]
            _check_size(folder.size, expected)
        assert tree[162].size == tree[997].size
