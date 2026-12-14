Fields of the Items
===================

A search or category listing yields :class:`~pynyaasi.client.client.ListItem` objects.
A detail lookup returns a :class:`~pynyaasi.client.client.ResourceItem` with the
description, uploader and file list when available.

.. _utc-upload-times:

Upload times in UTC
-------------------

Use ``item.datetime`` for local display and ``item.time`` for the same value as an
ISO 8601 string. To store a consistent datetime across hosts, read
:attr:`~pynyaasi.client.client.ListItem.datetime_utc` or
:attr:`~pynyaasi.client.client.ResourceItem.datetime_utc`. Both read-only properties
convert the Unix seconds in ``timestamp`` directly to UTC.

When daylight saving time ends, a local clock can show the same time twice.
For example, New York saw 01:30 twice on November 3, 2024. Subtract the UTC
values to measure the hour between those uploads.

.. doctest::

    >>> from dataclasses import replace
    >>> from pynyaasi.client import ListItem
    >>> from pynyaasi.nyaasi import CategoryType
    >>> item = ListItem(
    ...     id=1, category=CategoryType.ANIME_RAW, comments=0, title='Example',
    ...     url='https://nyaa.si/view/1', torrent_download_url=None,
    ...     magnet_url='magnet:?xt=urn:btih:' + '0' * 40, size_raw='1 MiB',
    ...     timestamp=1676778484, seeders=1, leechers=0, downloads=0,
    ...     is_trusted=False, is_remake=False, is_hidden=False,
    ... )
    >>> item.datetime_utc.isoformat()
    '2023-02-19T03:48:04+00:00'
    >>> first = replace(item, timestamp=1730611800)
    >>> second = replace(item, timestamp=1730615400)
    >>> first.datetime_utc.isoformat(), second.datetime_utc.isoformat()
    ('2024-11-03T05:30:00+00:00', '2024-11-03T06:30:00+00:00')
    >>> (second.datetime_utc - first.datetime_utc).total_seconds()
    3600.0

.. _category-codes:

Category codes and warnings
---------------------------

Both result types carry the site's category code in ``category_raw``. For a known
category, ``item.category`` is the site's enum member and ``item.category.value`` equals
``item.category_raw``. Store the site alongside the code because the same code can have
different meanings on the two sites.

Starting with 0.3.0, a new code such as ``7_1`` leaves ``category`` set to ``None`` and
emits :class:`~pynyaasi.client.client.NyaaFormatWarning`. The search can continue.
If you previously used ``item.category.value`` to store the code, use ``item.category_raw``
instead. Check ``item.category is not None`` before reading its name. If you construct
items yourself, the new trailing field defaults to ``None`` when omitted.

A missing, malformed or ambiguous category still raises :class:`~pynyaasi.client.client.NyaaParseError`.
The category link must point back to the site's search page. A query-only link
on a detail page points back to that resource, even if it carries a category
code. A parent navigation link alone cannot identify a resource. For a verified
hash hit, the client can match a new child such as ``1_999`` to its parent ``1_0``
using the original code.
The :ref:`search options <search-options>` you pass to the client still require known values.

To stop on the first unfamiliar category or unavailable count, filter
:class:`~pynyaasi.client.client.NyaaFormatWarning`. Pass your
search iterator to ``read_strictly`` below. Iteration must take place inside the
filter scope because creating an iterator does not fetch a page.
This offline example simulates a change on the second row.

.. doctest::

    >>> import warnings
    >>> from pynyaasi.client import NyaaFormatWarning
    >>> def read_strictly(rows):
    ...     with warnings.catch_warnings():
    ...         warnings.simplefilter('error', NyaaFormatWarning)
    ...         return list(rows)
    >>> def sample_codes():
    ...     yield '1_4'
    ...     warnings.warn(NyaaFormatWarning('https://nyaa.si', 'search', 'category',
    ...                                     'Unknown category code', page=1, resource_id=42))
    ...     yield '7_1'
    >>> try:
    ...     read_strictly(sample_codes())
    ... except NyaaFormatWarning as change:
    ...     print(change.field, change.page, change.resource_id)
    category 1 42

.. _unavailable-counts:

Unavailable counts
-------------------

Starting with 0.3.0, ``seeders``, ``leechers`` and ``downloads`` on both result
types and ``comments`` on ``ListItem`` have type ``Optional[int]``. This applies
to regular searches, direct detail lookups and verified :ref:`hash hits <hash-search>`.

* A reported zero stays ``0``. An ordinary listing row without a comment link
  also means zero comments.
* A ``-`` or ``Coming soon`` placeholder means the value is unavailable.
  The same applies when the site removes a statistic's header and cells together
  or omits its label and value on a detail page. Each affected field becomes
  ``None`` and emits :class:`~pynyaasi.client.client.NyaaFormatWarning`.
  Inspect ``warning.field`` to identify the counter. Other counts keep their values.
* A missing cell under a present header, a conflicting column label or an
  invalid number such as ``?`` raises :class:`~pynyaasi.client.client.NyaaParseError`.
  Earlier rows may already have been yielded.

When sorting or averaging, test for ``None`` explicitly. A truth test would
discard zeroes and inflate the average. JSON preserves the distinction.

.. doctest::

    >>> import json
    >>> counts = [4, None, 0, 2]
    >>> available = [n for n in counts if n is not None]
    >>> sorted(available)
    [0, 2, 4]
    >>> sum(available), len(available)
    (6, 3)
    >>> sum(available) / len(available) if available else None
    2.0
    >>> json.dumps(counts)
    '[4, null, 0, 2]'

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
Use ``tree is not None`` to check for a list. A truth test counts immediate
children, so it skips both a single file and an empty folder.

.. doctest::

    >>> from pynyaasi.client import Directory, File
    >>> tree = File('readme.txt', '1 Byte')
    >>> tree is not None, bool(tree), tree.is_folder
    (True, False, False)
    >>> folder = Directory('demo', [tree])
    >>> len(folder), folder[0].name, folder[0].size.raw
    (1, 'readme.txt', '1 Byte')

To collect all the files, check for a missing list first, then use
``is_folder`` to decide whether to descend into the node. This keeps a
single root file and distinguishes an empty list from a missing one.

.. doctest::

    >>> from pynyaasi.client import Directory, File
    >>> def displayed_files(tree):
    ...     if tree is None:
    ...         return None
    ...     if not tree.is_folder:
    ...         return [tree]
    ...     return [file for child in tree for file in displayed_files(child)]
    >>> leaf = File('empty.txt', '0 Bytes')
    >>> displayed_files(leaf) == [leaf]
    True
    >>> displayed_files(Directory('empty', []))
    []
    >>> displayed_files(None) is None
    True
    >>> root = Directory('root', [Directory('sub', [leaf]), File('notes.txt', '1 Byte')])
    >>> [file.name for file in displayed_files(root)]
    ['empty.txt', 'notes.txt']

When you build a :class:`~pynyaasi.client.directory.Directory` yourself, it
copies the list of children and keeps the same child objects. You can reuse
the list without changing a directory that is already a dictionary key.
To include later edits, construct a new directory from the updated list.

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
