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

.. note::

    Use ``is_hidden`` in place of the deprecated ``is_batch`` alias. Reading
    the alias emits a :class:`DeprecationWarning`. Neither name tells you whether
    an upload contains a complete series.
