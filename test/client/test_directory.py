import copy

import pytest

from pynyaasi.client.directory import Directory, File


@pytest.mark.unittest
class TestClientDirectory:
    @pytest.mark.parametrize('edit', ['append', 'replace', 'reverse', 'clear'])
    def test_directory_keeps_original_children(self, edit):
        children = [File('a', '1 Byte'), File('b', '2 Bytes')]
        folder = Directory('sub', children)
        equal = Directory('sub', [File('a', '1 Byte'), File('b', '2 Bytes')])
        parent = Directory('root', [folder])
        pairs = [(folder, equal), (parent, Directory('root', [equal]))]
        original_hashes = {node: hash(node) for node, _ in pairs}
        members = set(original_hashes)

        if edit == 'append':
            children.append(File('c', '3 Bytes'))
        elif edit == 'replace':
            children[0] = File('z', '7 Bytes')
        elif edit == 'reverse':
            children.reverse()
        else:
            children.clear()

        assert [child.name for child in folder] == ['a', 'b']
        assert len(folder) == 2
        assert len(parent) == 1
        for node, peer in pairs:
            assert node == peer
            assert hash(node) == hash(peer)
            assert original_hashes[node] == original_hashes[peer] == hash(node)
            assert node in members and peer in members
            assert node.size.bytes == 3
            assert str(node) == str(peer)
            assert repr(node) == repr(peer)

    def test_empty_directory_stays_empty_when_input_grows(self):
        children = []
        folder = Directory('empty', children)
        children.append(File('a', '1 Byte'))
        assert len(folder) == 0
        assert folder.size.bytes == 0

    def test_directory_slices_are_independent(self):
        a, b, c = File('a', '1 Byte'), File('b', '2 Bytes'), File('c', '3 Bytes')
        folder = Directory('root', [a, b, c])
        assert folder[-1] is c
        assert folder[::-1] == [c, b, a]
        assert folder[::2] == [a, c]
        assert folder[3:] == []
        first, second = folder[:], folder[:]
        assert isinstance(first, list)
        first.clear()
        assert second == list(folder) == [a, b, c]
        with pytest.raises(IndexError):
            folder[-4]
        with pytest.raises(TypeError):
            folder['a']
        with pytest.raises(ValueError):
            folder[::0]

    @pytest.mark.parametrize('node', [
        pytest.param(File('empty.txt', '0 Bytes'), id='file'),
        pytest.param(Directory('empty', []), id='empty-folder'),
    ])
    def test_childless_nodes_preserve_sequence_semantics(self, node):
        assert not node
        assert len(node) == 0
        assert node.size.bytes == 0
        assert node[:] == node[::-1] == []
        with pytest.raises(IndexError):
            node[-1]

    def test_displayed_folder_size_can_round_the_sum(self):
        folder = Directory('folder', [File('a', '1024 Bytes'), File('b', '513 Bytes')])
        assert [file.size.bytes for file in folder] == [1024, 513]
        assert sum(int(file.size) for file in folder) == 1537
        assert folder.size.raw == '1.5 KiB'
        assert folder.size.bytes == int(folder.size) == 1536

    def test_folder_estimate_is_independent_of_nesting(self):
        x, y, z = File('x', '1 KiB'), File('y', '513 Bytes'), File('z', '51 Bytes')
        sub = Directory('sub', [x, y, Directory('empty', [])])
        nested = Directory('root', [sub, z])
        flat = Directory('root', [x, y, z])

        # One byte lost by rounding the subfolder would change the parent to 1.5 KiB.
        assert sub.size.bytes == 1536
        assert sum(child.size.bytes for child in nested) == 1587
        assert sum(file.size.bytes for file in flat) == 1588
        assert nested.size.raw == flat.size.raw == '1.6 KiB'
        assert nested.size.bytes == flat.size.bytes == 1638

    @pytest.mark.parametrize('mib', [1100, 1170])
    def test_rounded_labels_cannot_recover_original_lengths(self, mib):
        label = f'{mib / 1024:.1f} GiB'
        assert label == '1.1 GiB'
        folder = Directory('group', [File(str(i), label) for i in range(24)])
        assert folder.size.raw == '26.4 GiB'
        assert folder.size.bytes == 28_346_784_154
        assert folder.size.bytes != 24 * mib * 1024 ** 2

    def test_simple(self, simple_dir, complex_dir, text_aligner):
        assert simple_dir == simple_dir
        assert simple_dir == copy.deepcopy(simple_dir)
        assert simple_dir != complex_dir
        assert simple_dir != 1
        assert simple_dir != None

        assert complex_dir == complex_dir
        assert complex_dir == copy.deepcopy(complex_dir)
        assert complex_dir != simple_dir

        assert hash(simple_dir) == hash(copy.deepcopy(simple_dir))
        assert hash(simple_dir) != hash(complex_dir)

        text_aligner.assert_equal(
            str(simple_dir),
            """
[AI-Raws][Fire Force] [folder, 20.6 GiB]
├── [AI-Raws] 炎炎の消防隊 #01 (BD HEVC 1920x1080 yuv444p10le FLAC)[00359E87].mkv [file, 1.1 GiB]
├── [AI-Raws] 炎炎の消防隊 #02 (BD HEVC 1920x1080 yuv444p10le FLAC)[DAC5E163].mkv [file, 807.8 MiB]
├── [AI-Raws] 炎炎の消防隊 #03 (BD HEVC 1920x1080 yuv444p10le FLAC)[ED84DE60].mkv [file, 1.1 GiB]
├── [AI-Raws] 炎炎の消防隊 #04 (BD HEVC 1920x1080 yuv444p10le FLAC)[4D006A6F].mkv [file, 935.0 MiB]
├── [AI-Raws] 炎炎の消防隊 #05 (BD HEVC 1920x1080 yuv444p10le FLAC)[25ACB9BA].mkv [file, 789.5 MiB]
├── [AI-Raws] 炎炎の消防隊 #06 (BD HEVC 1920x1080 yuv444p10le FLAC)[ABE87DE7].mkv [file, 1.1 GiB]
├── [AI-Raws] 炎炎の消防隊 #07 (BD HEVC 1920x1080 yuv444p10le FLAC)[BD4F5594].mkv [file, 956.5 MiB]
├── [AI-Raws] 炎炎の消防隊 #08 (BD HEVC 1920x1080 yuv444p10le FLAC)[62C1CD6B].mkv [file, 828.8 MiB]
├── [AI-Raws] 炎炎の消防隊 #09 (BD HEVC 1920x1080 yuv444p10le FLAC)[917EA0CE].mkv [file, 922.5 MiB]
├── [AI-Raws] 炎炎の消防隊 #10 (BD HEVC 1920x1080 yuv444p10le FLAC)[B310DA52].mkv [file, 656.0 MiB]
├── [AI-Raws] 炎炎の消防隊 #11 (BD HEVC 1920x1080 yuv444p10le FLAC)[7DB51188].mkv [file, 671.2 MiB]
├── [AI-Raws] 炎炎の消防隊 #12 (BD HEVC 1920x1080 yuv444p10le FLAC)[5B313F70].mkv [file, 718.8 MiB]
├── [AI-Raws] 炎炎の消防隊 #13 (BD HEVC 1920x1080 yuv444p10le FLAC)[B0A57086].mkv [file, 737.4 MiB]
├── [AI-Raws] 炎炎の消防隊 #14 (BD HEVC 1920x1080 yuv444p10le FLAC)[205D3328].mkv [file, 1017.5 MiB]
├── [AI-Raws] 炎炎の消防隊 #15 (BD HEVC 1920x1080 yuv444p10le FLAC)[F938397F].mkv [file, 874.5 MiB]
├── [AI-Raws] 炎炎の消防隊 #16 (BD HEVC 1920x1080 yuv444p10le FLAC)[635E0F84].mkv [file, 845.5 MiB]
├── [AI-Raws] 炎炎の消防隊 #17 (BD HEVC 1920x1080 yuv444p10le FLAC)[62A10712].mkv [file, 828.2 MiB]
├── [AI-Raws] 炎炎の消防隊 #18 (BD HEVC 1920x1080 yuv444p10le FLAC)[9EE1364F].mkv [file, 832.4 MiB]
├── [AI-Raws] 炎炎の消防隊 #19 (BD HEVC 1920x1080 yuv444p10le FLAC)[30EB7A35].mkv [file, 852.6 MiB]
├── [AI-Raws] 炎炎の消防隊 #20 (BD HEVC 1920x1080 yuv444p10le FLAC)[075B7425].mkv [file, 838.2 MiB]
├── [AI-Raws] 炎炎の消防隊 #21 (BD HEVC 1920x1080 yuv444p10le FLAC)[A92DBA56].mkv [file, 748.0 MiB]
├── [AI-Raws] 炎炎の消防隊 #22 (BD HEVC 1920x1080 yuv444p10le FLAC)[43A840DC].mkv [file, 820.5 MiB]
├── [AI-Raws] 炎炎の消防隊 #23 (BD HEVC 1920x1080 yuv444p10le FLAC)[4185E25F].mkv [file, 829.0 MiB]
├── [AI-Raws] 炎炎の消防隊 #24 (BD HEVC 1920x1080 yuv444p10le FLAC)[2B28C1FE].mkv [file, 851.3 MiB]
├── [AI-Raws] 炎炎の消防隊 ノンクレジットED (BD HEVC 1920x1080 yuv444p10le FLAC)[797400C4].mkv [file, 102.5 MiB]
├── [AI-Raws] 炎炎の消防隊 ノンクレジットED2 (BD HEVC 1920x1080 yuv444p10le FLAC)[40B0883F].mkv [file, 58.6 MiB]
├── [AI-Raws] 炎炎の消防隊 ノンクレジットOP (BD HEVC 1920x1080 yuv444p10le FLAC)[1B2232B5].mkv [file, 113.4 MiB]
└── [AI-Raws] 炎炎の消防隊 ノンクレジットOP2 (BD HEVC 1920x1080 yuv444p10le FLAC)[B452057F].mkv [file, 78.5 MiB]
            """
        )

        assert simple_dir.is_folder
        assert isinstance(simple_dir, Directory)
        assert len(simple_dir) == 28

        assert not simple_dir[0].is_folder
        assert isinstance(simple_dir[0], File)
        assert repr(simple_dir[0]) == \
               '<File [AI-Raws] 炎炎の消防隊 #01 (BD HEVC 1920x1080 yuv444p10le FLAC)[00359E87].mkv [file, 1.1 GiB]>'

        assert '1.0 GiB' < simple_dir[0].size < '1.2 GiB'
        assert '20 GiB' < simple_dir.size < '21 GiB'
