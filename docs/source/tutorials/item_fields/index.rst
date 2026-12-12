Fields of the Items
===================

:class:`pynyaasi.client.ListItem` is what a list of the site (a search, a category) gives, and
:class:`pynyaasi.client.ResourceItem` is what the page of a single torrent gives. Some of their fields are worth a
closer look.

Titles and file names
--------------------------

Both clients preserve repeated spaces inside titles, file names and directory names.
For example, a heading that starts with ``[EMBER]  Fire Force`` keeps both spaces after
the closing bracket. Detail pages supply the title for direct lookups and exact hash
matches. The client decodes HTML entities and strips surrounding layout whitespace.
File sizes are available separately through ``file.size``.

Download links
--------------------------

Not every torrent has a ``.torrent`` file, some of them (the old uploads of sukebei.nyaa.si are an example) are only
shared by their magnet link. ``torrent_download_url`` is ``None`` for them, in both classes, so check it before
you download:

.. code-block:: python

    from pynyaasi.client import SortBy, Order
    from pynyaasi.sukebei import SukebeiClient

    client = SukebeiClient()
    for item in client.iter_items_by_page(sort_by=SortBy.DATE, order=Order.ASC):
        # the oldest uploads have no .torrent file
        print(item.id, item.torrent_download_url, item.magnet_url)

Description
--------------------------

``ResourceItem.description_md`` is the description in Markdown, the way the uploader wrote it. It is not HTML:
``&``, ``<`` and ``>`` are what they look like, and the line breaks are kept.

Hidden torrents
--------------------------

``is_hidden`` tells a hidden torrent, which the site only shows to its uploader and to the moderators, so it is
``False`` for an anonymous client. ``is_trusted``, ``is_remake`` and ``is_hidden`` are mutually exclusive on the site.

The help page of the site (`nyaa.si/help <https://nyaa.si/help>`_) still says that orange entries are "batches of
completed series" and that grey ones are hidden torrents. The pages of the site do not follow that text: a hidden
torrent is the one in the list which gets the ``warning`` style, and nothing in the pages tells a batch. So there is
no field for batches.

.. note::

    ``is_hidden`` was called ``is_batch`` once, which is misleading: the site has no batch releases. ``is_batch``
    is still readable as a deprecated alias of ``is_hidden``, it emits a :class:`DeprecationWarning` and will be
    removed.
