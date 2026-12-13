"""Choose a sort key and direction for a listing on either site."""

from enum import unique, Enum


@unique
class SortBy(str, Enum):
    """
    Choose the field the site uses to order a listing.

    Pass a member as ``sort_by`` to :meth:`~pynyaasi.client.client.BaseClient.iter_items`.
    Leaving it unset lets the site choose its default order.

    Example::

        >>> from pynyaasi.client import SortBy
        >>> SortBy.DATE.value
        'id'
    """
    #: Number of comments.
    COMMENTS = 'comments'
    #: Displayed resource size.
    SIZE = 'size'
    #: Upload order, encoded by the site as ``id``.
    DATE = 'id'
    #: Number of peers seeding.
    SEEDERS = 'seeders'
    #: Number of peers downloading.
    LEECHERS = 'leechers'
    #: Completed download count.
    DOWNLOADS = 'downloads'


@unique
class Order(str, Enum):
    """
    Choose the direction for an explicit :class:`SortBy` key.

    The client sends the direction only when the caller supplies a sort key.

    Example::

        >>> from pynyaasi.client import Order
        >>> Order.ASC.value
        'asc'
    """
    #: Highest values first, the default for a supplied key.
    DESC = 'desc'
    #: Lowest values first.
    ASC = 'asc'
