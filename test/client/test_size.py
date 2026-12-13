import pytest

from pynyaasi.client import SizeProxy


@pytest.fixture
def size_0():
    return SizeProxy('0 Bytes')


@pytest.fixture()
def size_13_6_gib():
    return SizeProxy('13.6 GiB')


@pytest.mark.unittest
class TestClientSize:
    @pytest.mark.parametrize('text, expected', [
        ('0 Bytes', 0),
        ('1 Byte', 1),
        ('1 byte', 1),
        ('2 bytes', 2),
        ('1.5 KiB', 1536),
        ('1.2 KiB', 1229),
        ('1024 MiB', 1073741824),
        ('1.0 GiB', 1073741824),
        ('13.6 GiB', 14602888806),
    ])
    def test_displayed_bytes(self, text, expected):
        size = SizeProxy(text)
        assert type(size.bytes) is int
        assert size.bytes == int(size) == expected
        assert size.raw == repr(size) == text
        assert expected <= size <= expected

    def test_byte_count_is_read_only_and_follows_raw(self):
        size = SizeProxy('1 KiB')
        assert int(size) == 1024
        with pytest.raises(AttributeError):
            size.bytes = 2
        size.raw = '2 Bytes'
        assert size.bytes == int(size) == 2
        assert size == SizeProxy('2 Bytes')

    @pytest.mark.parametrize('text', [
        'not-a-size', 'bad Byte', 'bad Bytes', '1.5 Bytes', '1 unknownbytes', '1 Bytes/Y',
    ])
    def test_invalid_display_text(self, text):
        size = SizeProxy(text)
        with pytest.raises(ValueError):
            int(size)
        with pytest.raises(ValueError):
            _ = size.bytes

    def test_size_proxy(self, size_13_6_gib, size_0):
        assert repr(size_13_6_gib) == '13.6 GiB'
        assert size_13_6_gib >= '10G'
        assert size_13_6_gib > '10G'
        assert size_13_6_gib <= '100G'
        assert size_13_6_gib < '100G'

        assert repr(size_0) == '0 Bytes'
        assert size_0 >= 0
        assert size_0 < '1 bytes'
