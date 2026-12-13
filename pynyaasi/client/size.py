"""Compare the displayed sizes of search results, resources and files."""

import operator
import re
import warnings
from contextlib import contextmanager
from dataclasses import dataclass

from hbutils.scale import size_to_bytes


@contextmanager
def _suppress_warning():
    """Suppress conversion warnings about rounding fractional bytes."""
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore')
        yield


def _text_to_bytes(text):
    """Read byte labels from the sites and from formatted folder totals."""
    if isinstance(text, str):
        parts = text.rsplit(maxsplit=1)
        if len(parts) == 2:
            count, unit = parts
            if unit.lower() == 'bytes':
                return int(count)
            # The folder formatter emits zero in bits and whole bytes with one decimal
            # place. Older bitmath versions cannot read their own labels back.
            if count == '0.0' and unit in ('Bit', 'b'):
                return 0
            if unit.lower() == 'byte' or unit == 'B':
                whole = re.fullmatch(r'(\d+)(?:\.0)?', count)
                if whole:
                    return int(whole[1])
    with _suppress_warning():
        return size_to_bytes(text)


@dataclass(eq=False)
class SizeProxy:
    """
    Keep a size's original display text and compare its value in bytes.

    Two proxies are equal when their displayed sizes represent the same byte
    count. Strings and numbers can be used as ordering thresholds but compare
    unequal to a proxy. Changing :attr:`raw` affects subsequent comparisons,
    so proxies are unhashable. Use :attr:`bytes` or :class:`int` to obtain the
    integer byte count used for comparisons.

    Files use the site's size labels. Folders use the formatted sum of their
    files, including zero and byte counts below one KiB. Use the current
    byte count as an immutable key if the label may change.

    :param raw: The displayed file or folder size. Conversion happens on demand.
    :type raw: str
    :ivar raw: The current display text, including its unit.
    :vartype raw: str

    Example::

        >>> from pynyaasi.client import SizeProxy
        >>> sorted([SizeProxy('2.0 GiB'), SizeProxy('512 MiB')])
        [512 MiB, 2.0 GiB]
        >>> SizeProxy('1.0 GiB') == SizeProxy('1024.0 MiB')
        True
        >>> SizeProxy('1 KiB') == 1024
        False
    """

    #: The current display label, including its unit and precision.
    raw: str

    def __repr__(self):
        """
        Show the original size with its unit and precision.

        :return: The current value of :attr:`raw`.
        :rtype: str

        Example::

            >>> from pynyaasi.client import SizeProxy
            >>> repr(SizeProxy('1.0 GiB'))
            '1.0 GiB'
        """
        return self.raw

    def _compare(self, other, operation):
        """Order sizes by byte count, allowing reflected comparisons for other types."""
        if isinstance(other, SizeProxy):
            other_bytes = other.bytes
        else:
            try:
                other_bytes = _text_to_bytes(other)
            except TypeError:
                # size_to_bytes rejects unsupported operand types. Invalid size text still raises ValueError.
                return NotImplemented
        return operation(self.bytes, other_bytes)

    def __eq__(self, other):
        """
        Compare the byte counts of two proxies, even if their units differ.

        :param other: The value to compare with this size.
        :type other: object
        :return: Whether the counts match, or ``NotImplemented`` for other types.
        :rtype: bool or NotImplemented
        :raises ValueError: If either proxy contains invalid size text.

        Example::

            >>> from pynyaasi.client import SizeProxy
            >>> SizeProxy('1 KiB') == SizeProxy('1024 Bytes')
            True
            >>> SizeProxy('1 KiB') == '1024 Bytes'
            False
        """
        if not isinstance(other, SizeProxy):
            return NotImplemented
        return self.bytes == other.bytes

    @property
    def bytes(self) -> int:
        """
        Convert the current display text to an integer number of bytes.

        This read-only property reads :attr:`raw` on each access. It accepts
        integer byte labels such as ``1 Byte`` and ``2 Bytes`` and the folder
        formatter's labels such as ``0.0 Bit`` and ``14.0 Byte``. Converting a
        larger unit can yield fractional bytes, which are rounded to the
        nearest integer. The site rounds displayed sizes, so the result
        can only estimate the original file length.

        :return: The byte count represented by the current display text.
        :rtype: int
        :raises ValueError: If the display text cannot be parsed as a size.

        Example::

            >>> from pynyaasi.client import SizeProxy
            >>> size = SizeProxy('1.5 KiB')
            >>> size.bytes
            1536
            >>> size.raw = '1 Byte'
            >>> size.bytes
            1
        """
        return _text_to_bytes(self.raw)

    def __int__(self) -> int:
        """
        Return :attr:`bytes` for use with :class:`int`.

        :return: The byte count represented by the current display text.
        :rtype: int
        :raises ValueError: If the display text cannot be parsed as a size.

        Example::

            >>> from pynyaasi.client import SizeProxy
            >>> int(SizeProxy('1.0 GiB'))
            1073741824
        """
        return self.bytes

    def __gt__(self, other):
        """
        Check whether this size is greater than another size in bytes.

        :param other: A proxy, a size string or a numeric byte count.
        :type other: SizeProxy or str or int or float
        :return: The comparison result, or ``NotImplemented`` for an unsupported operand.
        :rtype: bool or NotImplemented
        :raises ValueError: If either size contains invalid text.
        :raises TypeError: If neither operand supports the comparison.

        Example::

            >>> from pynyaasi.client import SizeProxy
            >>> SizeProxy('1 GiB') > '512 MiB'
            True
        """
        return self._compare(other, operator.gt)

    def __ge__(self, other):
        """
        Check whether this size is greater than or equal to another size in bytes.

        :param other: A proxy, a size string or a numeric byte count.
        :type other: SizeProxy or str or int or float
        :return: The comparison result, or ``NotImplemented`` for an unsupported operand.
        :rtype: bool or NotImplemented
        :raises ValueError: If either size contains invalid text.
        :raises TypeError: If neither operand supports the comparison.

        Example::

            >>> from pynyaasi.client import SizeProxy
            >>> SizeProxy('1 KiB') >= 1024
            True
        """
        return self._compare(other, operator.ge)

    def __lt__(self, other):
        """
        Check whether this size is less than another size in bytes.

        :param other: A proxy, a size string or a numeric byte count.
        :type other: SizeProxy or str or int or float
        :return: The comparison result, or ``NotImplemented`` for an unsupported operand.
        :rtype: bool or NotImplemented
        :raises ValueError: If either size contains invalid text.
        :raises TypeError: If neither operand supports the comparison.

        Example::

            >>> from pynyaasi.client import SizeProxy
            >>> SizeProxy('1 KiB') < '2 KiB'
            True
        """
        return self._compare(other, operator.lt)

    def __le__(self, other):
        """
        Check whether this size is less than or equal to another size in bytes.

        :param other: A proxy, a size string or a numeric byte count.
        :type other: SizeProxy or str or int or float
        :return: The comparison result, or ``NotImplemented`` for an unsupported operand.
        :rtype: bool or NotImplemented
        :raises ValueError: If either size contains invalid text.
        :raises TypeError: If neither operand supports the comparison.

        Example::

            >>> from pynyaasi.client import SizeProxy
            >>> SizeProxy('1 GiB') <= SizeProxy('1024 MiB')
            True
        """
        return self._compare(other, operator.le)
