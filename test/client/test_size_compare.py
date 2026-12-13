import operator

import pytest

from pynyaasi.client import SizeProxy


@pytest.mark.unittest
class TestSizeProxyEquality:
    def test_equivalent_units_compare_equal(self):
        assert SizeProxy('1.0 GiB') == SizeProxy('1024.0 MiB')
        assert not (SizeProxy('1.0 GiB') != SizeProxy('1024.0 MiB'))

    def test_different_sizes_compare_unequal(self):
        assert SizeProxy('1.0 GiB') != SizeProxy('1023.0 MiB')
        assert not (SizeProxy('1.0 GiB') == SizeProxy('1024.1 MiB'))

    def test_zero_and_repeated_comparisons(self):
        zero = SizeProxy('0 Bytes')
        other = SizeProxy('0 KiB')
        for _ in range(3):
            assert zero == other
            assert not (other != zero)
            assert zero <= other <= zero

    @pytest.mark.parametrize('other', ['1.0 GiB', '1024.0 MiB', 1073741824, 1073741824.0])
    def test_only_proxies_are_equal_by_size(self, other):
        size = SizeProxy('1.0 GiB')
        assert size != other
        assert other != size
        assert not (size == other)
        assert not (other == size)

    def test_comparisons_follow_changes_to_raw(self):
        size = SizeProxy('1.0 GiB')
        other = SizeProxy('1024.0 MiB')
        assert size == other
        assert size.raw == repr(size) == '1.0 GiB'
        assert other.raw == repr(other) == '1024.0 MiB'
        size.raw = '0 Bytes'
        assert size != other
        assert size < other
        assert size != 0
        assert repr(size) == '0 Bytes'

    def test_unrelated_operands_compare_false(self):
        assert (SizeProxy('1.0 GiB') == object()) is False
        assert (SizeProxy('1.0 GiB') != object()) is True

    def test_proxy_stays_unhashable(self):
        with pytest.raises(TypeError):
            hash(SizeProxy('1.0 GiB'))


@pytest.mark.unittest
class TestSizeProxyOrdering:
    def test_sorting_two_proxies(self):
        sizes = [SizeProxy('2.0 GiB'), SizeProxy('512 MiB')]
        assert [repr(s) for s in sorted(sizes)] == ['512 MiB', '2.0 GiB']

    def test_all_operators_with_proxy_operands(self):
        big = SizeProxy('2.0 GiB')
        small = SizeProxy('512 MiB')
        assert big > small
        assert big >= small
        assert small < big
        assert small <= big
        assert not (big < small)
        assert not (small > big)

    def test_equivalent_units_tie_in_both_directions(self):
        a, b = SizeProxy('1.0 GiB'), SizeProxy('1024.0 MiB')
        assert a <= b
        assert a >= b
        assert not (a < b)
        assert not (a > b)
        assert b <= a
        assert b >= a
        assert not (b < a)
        assert not (b > a)

    def test_min_max_and_stable_sort(self):
        sizes = [SizeProxy('2.0 GiB'), SizeProxy('512 MiB'), SizeProxy('1.0 GiB'), SizeProxy('0 Bytes')]
        assert repr(min(sizes)) == '0 Bytes'
        assert repr(max(sizes)) == '2.0 GiB'
        tied = [SizeProxy('1.0 GiB'), SizeProxy('1024.0 MiB')]
        assert [s.raw for s in sorted(tied)] == ['1.0 GiB', '1024.0 MiB']
        assert min(tied) is max(tied) is tied[0]

    def test_ordering_still_accepts_strings_and_numbers(self):
        size = SizeProxy('13.6 GiB')
        assert size >= '10G'
        assert size > '10G'
        assert size <= '100G'
        assert size < '100G'
        assert SizeProxy('0 Bytes') >= 0
        assert 0 < size < 2 ** 34
        assert '512 MiB' < size <= '13.6 GiB'
        assert 1024.0 >= SizeProxy('1 KiB') >= 1024.0

    @pytest.mark.parametrize('compare', [operator.lt, operator.le, operator.gt, operator.ge])
    def test_bad_size_text_preserves_conversion_error(self, compare):
        size = SizeProxy('1 KiB')
        for text in ['not-a-size', 'bad Byte', 'bad Bytes', '1.5 Bytes', '1 unknownbytes', '1 Bytes/Y']:
            with pytest.raises(ValueError):
                compare(size, text)

    @pytest.mark.parametrize('compare', [operator.lt, operator.le, operator.gt, operator.ge])
    def test_unsupported_operand(self, compare):
        with pytest.raises(TypeError):
            compare(SizeProxy('1 KiB'), object())

    def test_other_operand_can_handle_reflected_ordering(self):
        class Limit:
            def __gt__(self, size):
                return size < '2 GiB'

        assert SizeProxy('1 GiB') < Limit()
        assert not (SizeProxy('2 GiB') < Limit())
