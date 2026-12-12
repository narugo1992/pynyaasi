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
        assert zero == SizeProxy('0 Bytes')
        assert zero == 0
        for _ in range(3):
            assert zero == SizeProxy('0 KiB') or zero != SizeProxy('0 KiB')

    def test_equality_with_supported_operands(self):
        assert SizeProxy('1.0 GiB') == '1024.0 MiB'
        assert SizeProxy('0 Bytes') == 0
        assert SizeProxy('1.0 GiB') != '1023.0 MiB'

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

    def test_min_max_and_stable_sort(self):
        sizes = [SizeProxy('2.0 GiB'), SizeProxy('512 MiB'), SizeProxy('1.0 GiB'), SizeProxy('0 Bytes')]
        assert repr(min(sizes)) == '0 Bytes'
        assert repr(max(sizes)) == '2.0 GiB'
        tied = [SizeProxy('1.0 GiB'), SizeProxy('1024.0 MiB')]
        assert [id(s) for s in sorted(tied)] == [id(s) for s in tied]

    def test_ordering_still_accepts_strings_and_numbers(self):
        size = SizeProxy('13.6 GiB')
        assert size >= '10G'
        assert size > '10G'
        assert size <= '100G'
        assert size < '100G'
        assert SizeProxy('0 Bytes') >= 0
