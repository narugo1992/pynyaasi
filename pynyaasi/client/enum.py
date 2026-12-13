"""Choose a sort key and direction for a listing on either site."""

from enum import unique, Enum


@unique
class SortBy(str, Enum):
    """
    Choose the field the site uses to order a listing.

    Pass a member as ``sort_by`` to :meth:`~pynyaasi.client.client.BaseClient.iter_items`.
    Leaving it unset lets the site choose its default order.

    :cvar COMMENTS: Number of comments.
    :cvar SIZE: Displayed resource size.
    :cvar DATE: Upload order, encoded by the site as ``id``.
    :cvar SEEDERS: Number of peers seeding.
    :cvar LEECHERS: Number of peers downloading.
    :cvar DOWNLOADS: Completed download count.

    Example::

        >>> from pynyaasi.client import SortBy
        >>> SortBy.DATE.value
        'id'
    """
    COMMENTS = 'comments'
    SIZE = 'size'
    DATE = 'id'
    SEEDERS = 'seeders'
    LEECHERS = 'leechers'
    DOWNLOADS = 'downloads'


@unique
class Order(str, Enum):
    """
    Choose the direction for an explicit :class:`SortBy` key.

    The client sends the direction only when the caller supplies a sort key.

    :cvar DESC: Highest values first, the default for a supplied key.
    :cvar ASC: Lowest values first.

    Example::

        >>> from pynyaasi.client import Order
        >>> Order.ASC.value
        'asc'
    """
    DESC = 'desc'
    ASC = 'asc'
