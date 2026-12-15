Fields of the Items
===================

A search or category listing yields :class:`~pynyaasi.client.client.ListItem` objects.
A detail lookup returns a :class:`~pynyaasi.client.client.ResourceItem` with the
description, uploader and file list when available. Both direct lookups and exact hash
searches identify the resource by its metadata and read the description and files
from their own panels. Notices and comments may move around the page. Competing
resource panels raise :class:`~pynyaasi.client.client.NyaaParseError`.

.. _typed-results:

Type checking search results
-----------------------------

Import the client from :mod:`pynyaasi.nyaasi` or :mod:`pynyaasi.sukebei` and
the result types from :mod:`pynyaasi.client`. For either site, ``iter_items()``
and ``iter_items_by_page()`` return an ``Iterator[ListItem]``. A successful
``get_resource(item.id)`` returns a ``ResourceItem``. Both expose the read-only
``datetime_utc`` property as a ``datetime``. See :ref:`installed-types` to check
the annotations in a built package.

Use ``is not None`` to narrow an optional field before reading its attributes
or doing arithmetic. For example, pass ``resource.directory_tree`` and
``resource.seeders`` to this function. A file with no children and a count of
zero are both valid values.

.. doctest::

    >>> from typing import Optional
    >>> from pynyaasi.client import DirectoryTreeNode, File
    >>> def summary(root: Optional[DirectoryTreeNode], seeders: Optional[int]) -> str:
    ...     name = root.name if root is not None else 'File list unavailable'
    ...     count = str(seeders) if seeders is not None else 'unknown'
    ...     return f'{name} ({count} seeders)'
    >>> summary(File('readme.txt', '1 Byte'), 0)
    'readme.txt (0 seeders)'
    >>> summary(None, None)
    'File list unavailable (unknown seeders)'

For a category's text code, use ``category_raw``. Check ``category is not None``
before accessing its name. Use ``isinstance(item.category, CategoryType)`` when
you need a particular site's enum. Both sites use string enums, so the
client still checks the selected site when iteration starts.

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

To stop on the first format change, filter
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

.. _download-links:

Submitters and download links
-----------------------------

A submitter can be plain text, such as an anonymous label, or a link to a
profile on the same site. In the first case ``submitter_url`` is ``None``.
When a signed-in viewer sees an annotated profile, ``submitter`` contains the
linked name alone. The client leaves out address annotations, including
those following an unlinked ``Anonymous`` label. An empty name, competing
profiles or a broken link raises
:class:`~pynyaasi.client.client.NyaaParseError`.

Both clients verify that a download points to the same site and the requested
resource's ``/download/<id>.torrent`` path. The client resolves relative links on
the response page without fetching the target. An unrelated help button has no
effect, even when its path contains ``/help/download/``. Conflicting resource IDs,
foreign download targets and magnets that disagree with the detail page's
info hash raise :class:`~pynyaasi.client.client.NyaaParseError`.

Some older uploads have only a magnet link. Check ``torrent_download_url``
before using it. Both result classes use ``None`` when the page has no torrent
download link. A direct lookup can also return ``magnet_url=None`` if there is
no magnet link. A verified hash search requires a matching magnet.

.. code-block:: python

    from pynyaasi.client import SortBy, Order
    from pynyaasi.sukebei import SukebeiClient

    client = SukebeiClient()
    for item in client.iter_items_by_page(sort_by=SortBy.DATE, order=Order.ASC):
        print(item.id, item.torrent_download_url, item.magnet_url)

.. _description:
.. _detail-text:

Detail fields and text
----------------------

Starting with 0.3.0, check ``resource.information is None`` before treating the
value as a string. The argument keeps its position when constructing
:class:`~pynyaasi.client.client.ResourceItem` yourself. The two text fields
distinguish the following cases.

.. list-table::
   :header-rows: 1

   * - Evidence on the page
     - ``information``
     - ``description_md``
   * - Whole field absent
     - ``None`` and a format warning
     - ``None``
   * - Present but empty
     - ``''``
     - ``''``
   * - Text matching a site default
     - ``'No information.'``
     - ``'#### No description.'``

An uploader can write the same words the site displays by default. The rendered
page gives no reliable indication of who supplied them. Preserve this distinction
when storing data. A display layer can choose its own fallback for missing values.

.. doctest::

    >>> import json
    >>> values = [None, '', 'No information.']
    >>> json.dumps(values)
    '[null, "", "No information."]'
    >>> [text if text is not None else '(missing)' for text in values]
    ['(missing)', '', 'No information.']

``description_md`` preserves decoded Markdown, including indentation, line breaks
and literal characters such as ``&`` and ``<``. An information URL remains a string.

A new, unambiguous pair such as ``Views`` and its value produces a
:class:`~pynyaasi.client.client.NyaaFormatWarning`. Its ``field`` is the
normalised label (``views``). The client skips the value and keeps the original
resource fields. A label without a matching cell, conflicting labels such as
``Downloads`` and ``Completed``, or a missing info hash raises
:class:`~pynyaasi.client.client.NyaaParseError`.

Detail warnings apply to direct lookups and verified hash hits that pass the
filters. The latter return a list item, so check the warning to learn about
a change in a detail-only field. Use the :ref:`strict warning filter <category-codes>`
in site checks to catch unexpected additions and omissions.

Files and folders
--------------------------

``ResourceItem.directory_tree`` can be a single file, a directory or ``None``.
Starting with 0.3.0, check ``file_list_unavailable_reason`` when a lookup has no
tree. The site can explicitly report ``'unavailable'`` or ``'too_many_files'``.
A present root has no absence reason. Callers constructing a resource can omit
this last argument, which defaults to ``None``.

A normal heading with no file list, contradictory messages or damaged entries
raise :class:`~pynyaasi.client.client.NyaaParseError` during the lookup. File
counts alone cannot establish that the site withheld a list. Collapsing a
folder leaves its children in the tree. A hidden entry or a file name split
across competing markers makes the list ambiguous.

.. code-block:: python

    from pynyaasi.client import NyaaParseError
    from pynyaasi.nyaasi import NyaaSiClient

    try:
        resource = NyaaSiClient().get_resource(888404)
    except NyaaParseError as error:
        print(error.resource_id, error.reason)
    else:
        if resource.directory_tree is not None:
            print(resource.directory_tree.name)
        elif resource.file_list_unavailable_reason == 'too_many_files':
            print('The site limits the number of files it can display.')
        elif resource.file_list_unavailable_reason == 'unavailable':
            print('The site has no file list for this resource.')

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
