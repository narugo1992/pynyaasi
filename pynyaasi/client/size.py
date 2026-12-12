import re
import warnings
from contextlib import contextmanager
from dataclasses import dataclass

from hbutils.scale import size_to_bytes


@contextmanager
def _suppress_warning():
    """
    A context manager that suppresses warnings temporarily.

    This context manager captures and temporarily suppresses warnings that occur within the context. It can be used to avoid displaying warning messages in specific parts of the code.

    Usage:
    ```python
    with _suppress_warning():
        # Code where warnings are temporarily suppressed
    ```

    :raises: Any exceptions or warnings that occur within the context are not displayed.
    """
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore')
        yield


def _text_to_bytes(text):
    """
    Convert a text representation of size to bytes.

    This function takes a text representation of a size (e.g., "1.5 GB") and converts it to the equivalent number of bytes.

    :param str text: The text representation of the size.
    :return: The size in bytes.
    :rtype: int

    :raises: It may raise warnings related to size conversions, which are temporarily suppressed during the conversion.
    """
    if isinstance(text, str) and 'bytes' in text.lower():
        return int(' '.join(re.split(r'\s+', text)[:-1]))
    else:
        with _suppress_warning():
            return size_to_bytes(text)


@dataclass(eq=False)
class SizeProxy:
    """
    Represents a proxy for managing and comparing sizes.

    The `SizeProxy` data class is designed to handle and compare sizes represented as text.

    Comparisons use the byte value the display text stands for, not the text itself, so
    equivalent units are equal::

        >>> sorted([SizeProxy('2.0 GiB'), SizeProxy('512 MiB')])
        [512 MiB, 2.0 GiB]
        >>> SizeProxy('1.0 GiB') == SizeProxy('1024.0 MiB')
        True
        >>> SizeProxy('2.0 GiB') > SizeProxy('512 MiB')
        True

    ``<``, ``<=``, ``>`` and ``>=``, and ``==``, accept another ``SizeProxy``, an ``int``,
    a ``float`` or a size string such as ``'10G'``. Any other operand is not comparable:
    ordering raises the converter's error and ``==`` returns ``False``. The display string
    in :attr:`raw` is kept as written and does not take part in comparisons. The value is
    mutable, so it stays unhashable and cannot be used as a set member or dictionary key.

    :param str raw: The raw text representation of the size.

    :ivar raw: The raw text representation of the size.
    :vartype raw: str
    """

    raw: str

    def __repr__(self):
        return self.raw

    @staticmethod
    def _as_bytes(other):
        """
        Convert an operand of a comparison to a byte count.

        A ``SizeProxy`` is read through its own value, so two proxies compare by
        the same number that ordering uses. Supported plain operands (``int``,
        ``float``, ``str``) keep the behaviour they had.

        :param other: The operand to convert.
        :return: The size in bytes, or ``NotImplemented`` for an unsupported type.
        :rtype: int or NotImplemented
        """
        if isinstance(other, SizeProxy):
            return other._bytes
        try:
            return _text_to_bytes(other)
        except (TypeError, ValueError):
            return NotImplemented

    def __eq__(self, other):
        """
        Compare two sizes by their byte value.

        ``SizeProxy('1.0 GiB') == SizeProxy('1024.0 MiB')`` is ``True``: the
        display string is preserved but does not decide equality. The value stays
        mutable, so it stays unhashable (``hash()`` raises ``TypeError``).

        :param other: The size to compare with.
        :return: True if both sizes are the same number of bytes.
        :rtype: bool
        """
        other_bytes = self._as_bytes(other)
        if other_bytes is NotImplemented:
            return NotImplemented
        return self._bytes == other_bytes

    @property
    def _bytes(self):
        """
        Get the size in bytes.

        :return: The size in bytes.
        :rtype: int
        """
        return _text_to_bytes(self.raw)

    def __gt__(self, other):
        """
        Compare if the size is greater than another size.

        :param other: The size to compare with.
        :type other: str
        :return: True if the size is greater than the other size, False otherwise.
        :rtype: bool
        """
        with _suppress_warning():
            return self._bytes > self._as_bytes(other)

    def __ge__(self, other):
        """
        Compare if the size is greater than or equal to another size.

        :param other: The size to compare with.
        :type other: str
        :return: True if the size is greater than or equal to the other size, False otherwise.
        :rtype: bool
        """
        with _suppress_warning():
            return self._bytes >= self._as_bytes(other)

    def __lt__(self, other):
        """
        Compare if the size is less than another size.

        :param other: The size to compare with.
        :type other: str
        :return: True if the size is less than the other size, False otherwise.
        :rtype: bool
        """
        with _suppress_warning():
            return self._bytes < self._as_bytes(other)

    def __le__(self, other):
        """
        Compare if the size is less than or equal to another size.

        :param other: The size to compare with.
        :type other: str
        :return: True if the size is less than or equal to the other size, False otherwise.
        :rtype: bool
        """
        with _suppress_warning():
            return self._bytes <= self._as_bytes(other)
