Fields of the Items
===================

A search or category listing yields :class:`~pynyaasi.client.client.ListItem` objects.
A detail lookup returns a :class:`~pynyaasi.client.client.ResourceItem` with the
description, uploader and file list when available.

Titles and file names
--------------------------

Both clients preserve repeated spaces inside titles, file names and directory names.
For example, a heading that starts with ``[EMBER]  Fire Force`` keeps both spaces after
the closing bracket. Detail pages supply the title for direct lookups and exact hash
matches. The client decodes HTML entities and strips surrounding layout whitespace.
File sizes are available separately through ``file.size``.

Download links
--------------------------

Some older uploads on sukebei.nyaa.si have only a magnet link. Check
``torrent_download_url`` before using it. Both result classes use ``None`` when
the page has no torrent download link.

.. code-block:: python

    from pynyaasi.client import SortBy, Order
    from pynyaasi.sukebei import SukebeiClient

    client = SukebeiClient()
    for item in client.iter_items_by_page(sort_by=SortBy.DATE, order=Order.ASC):
        print(item.id, item.torrent_download_url, item.magnet_url)

Description
--------------------------

``ResourceItem.description_md`` preserves the uploader's Markdown, including
line breaks and literal characters such as ``&`` and ``<``. A missing description
element gives ``None``. An empty one gives ``''``. A placeholder on the page
remains text.

Files and folders
--------------------------

``ResourceItem.directory_tree`` can be a single file, a directory or ``None``.
The last case covers both an unavailable list and one too long for the site to display.
Use ``tree is not None`` to check for a list. A file has no children, so a truth
test alone would hide a single-file upload.

.. doctest::

    >>> from pynyaasi.client import Directory, File
    >>> tree = File('readme.txt', '1 Byte')
    >>> tree is not None, bool(tree), tree.is_folder
    (True, False, False)
    >>> folder = Directory('demo', [tree])
    >>> len(folder), folder[0].name, folder[0].size.raw
    (1, 'readme.txt', '1 Byte')

Hidden torrents
--------------------------

A listing uses one status style per row. The ``warning`` style sets ``is_hidden``.
On a detail page, a dark grey heading signals that the torrent is hidden.
The page can also mark it as trusted. A matching hash redirect reads that
detail page, so check ``is_hidden``, ``is_trusted`` and ``is_remake`` separately.

.. _visibility-migration:

Upgrading to 0.3.0
--------------------------

Version 0.3.0 removes the read-only ``is_batch`` alias from both
:class:`~pynyaasi.client.client.ListItem` and :class:`~pynyaasi.client.client.ResourceItem`.
The last version with the alias is 0.2.1. Reading it there emits a
:class:`DeprecationWarning`. In 0.3.0 the same read raises :class:`AttributeError`.

For visibility checks, make this change before upgrading. The new line works
on both versions.

.. code-block:: diff

    - hidden = item.is_batch
    + hidden = item.is_hidden

Check field names stored in strings too. After the upgrade,
``getattr(item, 'is_batch', False)`` silently returns ``False`` even for a hidden
resource. Use ``is_hidden`` when constructing or updating records. Assigning
to ``item.is_batch`` can create an unrelated attribute on that instance.

The old name never identified a complete series. Check the title and file
list separately if you need to know what an upload contains. For example,
a public upload can have “Batch” in its title.

.. doctest::

    >>> from pynyaasi.client import ListItem
    >>> from pynyaasi.nyaasi import CategoryType
    >>> item = ListItem(
    ...     id=1, category=CategoryType.ANIME_RAW, comments=0, title='Series (Batch)',
    ...     url='https://nyaa.si/view/1', torrent_download_url=None,
    ...     magnet_url='magnet:?xt=urn:btih:' + '0' * 40, size_raw='5 GiB',
    ...     timestamp=1676778484, seeders=2, leechers=0, downloads=4,
    ...     is_trusted=False, is_remake=False, is_hidden=False,
    ... )
    >>> item.is_hidden
    False
