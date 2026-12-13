"""
Resolve search options to enum members and their values.

The two sites share some codes, so a member also identifies which site's enum the caller chose.
"""
import re
from enum import Enum
from typing import Type


def _strip_name(text):
    """
    Strip special characters and convert to lowercase.

    :param text: The input text
    :type text: str
    :return: The stripped and lowercase version of the input text
    :rtype: str
    """
    return re.sub(r'[\W_]+', '', text).lower()


def load_from_enum(text, enum_class: Type[Enum]):
    """
    Resolve a member, name or string value in the requested enum.

    Values match exactly. Names ignore case, spaces, underscores and punctuation.
    A member must belong to ``enum_class``, even when another enum uses the same string value.

    :param text: A member of ``enum_class``, its name or its string value.
    :type text: enum.Enum or str
    :param enum_class: The enum to search.
    :type enum_class: type[enum.Enum]
    :return: The matching member of ``enum_class``.
    :rtype: enum.Enum
    :raises TypeError: For a member of another enum or any other unsupported type.
    :raises ValueError: If the string matches no member.

    Example::

        >>> from pynyaasi.nyaasi import CategoryType
        >>> from pynyaasi.utils import load_from_enum
        >>> load_from_enum('Anime Raw', CategoryType) is CategoryType.ANIME_RAW
        True
    """
    # Both sites' enums inherit from str, so check their class before matching strings.
    if isinstance(text, enum_class):
        return text
    if isinstance(text, Enum) or not isinstance(text, str):
        raise TypeError(f'Expected {enum_class.__module__}.{enum_class.__qualname__} or a string, '
                        f'got {type(text).__module__}.{type(text).__qualname__}.')

    for item in enum_class.__members__.values():
        if item.value == text or _strip_name(item.name) == _strip_name(text):
            return item

    raise ValueError(f'Unknown value of {text!r} from {enum_class!r}.')


def load_text_from_enum(text, enum_class: Type[Enum]):
    """
    Return the value of a member resolved by :func:`load_from_enum`.

    The client uses this value as a search parameter. Only members of the requested enum
    can supply their value directly.

    :param text: A member of ``enum_class``, its name or its string value.
    :type text: enum.Enum or str
    :param enum_class: The enum to search.
    :type enum_class: type[enum.Enum]
    :return: The matching member's value.
    :rtype: Any
    :raises TypeError: For a member of another enum or any other unsupported type.
    :raises ValueError: If the string matches no member.

    Example::

        >>> from pynyaasi.nyaasi import CategoryType
        >>> from pynyaasi.utils import load_text_from_enum
        >>> load_text_from_enum(CategoryType.ANIME_RAW, CategoryType)
        '1_4'
    """
    return load_from_enum(text, enum_class).value
