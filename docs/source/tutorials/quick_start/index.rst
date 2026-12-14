Quick Start
===================

The search and detail examples contact the sites when you run them. The size examples
at the end of this page work offline.

nyaa.si
-------------------

.. code-block:: python

    from pynyaasi.client import SortBy
    from pynyaasi.nyaasi import NyaaSiClient, CategoryType

    # create nyaa.si client
    client = NyaaSiClient()

    # The iterator fetches the next page when you finish the current one.
    for item in client.iter_items('fire force'):
        print(item)

    # search `fire force`, raw anime (without subtitle) only, order by comments
    for item in client.iter_items('fire force', category=CategoryType.ANIME_RAW, sort_by=SortBy.COMMENTS):
        print(item)

    # get resource on nyaa.si with id
    resource = client.get_resource(1639366)

    # see basic information
    print(resource.id)  # 1639366
    print(resource.title)  # [AI-Raws] 炎炎ノ消防隊 / Fire Force S1 BDRip 1080p MKV
    print(resource.time)  # 2023-02-19T03:48:04+00:00 on a host set to UTC
    print(resource.datetime_utc.isoformat())  # 2023-02-19T03:48:04+00:00 on every host
    print(resource.is_trusted)  # False
    print(resource.is_remake)  # False
    print(resource.torrent_download_url)  # https://nyaa.si/download/1639366.torrent
    print(resource.submitter)  # Anonymous

    # the file tree of the torrent is also here
    print(resource.directory_tree)
    # [AI-Raws][Fire Force] [folder, 20.6 GiB]
    # ├── [AI-Raws] 炎炎の消防隊 #01 (BD HEVC 1920x1080 yuv444p10le FLAC)[00359E87].mkv [file, 1.1 GiB]
    # ├── [AI-Raws] 炎炎の消防隊 #02 (BD HEVC 1920x1080 yuv444p10le FLAC)[DAC5E163].mkv [file, 807.8 MiB]
    # └── ...

Upload times
-------------------

On both sites, list and detail items store the upload instant in ``timestamp`` as Unix
seconds. The ``datetime`` property uses the host's local time zone, including the UTC
offset at the time of the upload. The ``time`` property returns ``datetime.isoformat()``.
For example, ``1676778484`` appears as ``2023-02-19T03:48:04+00:00`` in UTC and
``2023-02-19T11:48:04+08:00`` in Asia/Shanghai.

Starting with 0.3.0, read ``datetime_utc`` for a timezone-aware UTC datetime on any host.
Use it or ``timestamp`` to :ref:`compare uploads across a clock change <utc-upload-times>`.

sukebei.nyaa.si
-------------------

``SukebeiClient`` works in the same way, with its own ``CategoryType``.

.. code-block:: python

    from pynyaasi.client import SortBy
    from pynyaasi.sukebei import SukebeiClient, CategoryType

    # create sukebei.nyaa.si client
    client = SukebeiClient()

    # Search the Art - Anime category and sort by comment count.
    for item in client.iter_items('euphoria', category=CategoryType.ART_ANIME, sort_by=SortBy.COMMENTS):
        print(item)

    # get resource on sukebei.nyaa.si with id
    resource = client.get_resource(3973877)

.. _search-options:

Search options
-------------------

Import ``CategoryType`` and ``FilterType`` from the same module as the client. For example, the code
``'1_4'`` means ``ANIME_RAW`` on nyaa.si and ``ART_MANGA`` on sukebei.nyaa.si. Passing the category
member keeps that distinction. Passing the string ``'1_4'`` explicitly selects the client's own category.

Both ``iter_items`` and ``iter_items_by_page`` accept enum members, exact string values and names
such as ``'Anime Raw'``. Names ignore case, spaces, underscores and punctuation. By default the client
searches all categories without a filter and uses the site's ordering. Both clients share
:class:`~pynyaasi.client.enum.SortBy` and :class:`~pynyaasi.client.enum.Order`. The client uses
``order`` only when you supply ``sort_by``.

The first attempt to read an item checks the options before sending a request. A member of the
wrong enum or an unrelated object with a ``value`` attribute raises ``TypeError``. An unknown string
raises ``ValueError``. If the site returns a new category, you can still read the row and
the rest of the page. The client preserves the code in ``category_raw``, sets ``category`` to
``None`` and emits :class:`~pynyaasi.client.client.NyaaFormatWarning`.
See :ref:`category-codes` for migration and strict validation.

The client reads statistics by their table headers, so a labelled extra column
or a change in column order can leave the results unchanged. Ambiguous rows
raise :class:`~pynyaasi.client.client.NyaaParseError`. If a count is unavailable,
its value is ``None`` and the client emits a format warning. Use
``item.seeders is not None`` to include rows with zero seeders.
See :ref:`unavailable-counts` for examples.

.. _hash-search:

Searching by info hash
-----------------------

Both clients accept a 40-digit hexadecimal or 32-character Base32 info hash in either case.
You can pass a line read from a text file directly. If the whole line is a hash after removing
surrounding whitespace, the client sends lowercase hexadecimal or uppercase Base32. Spaces
inside a query are never removed. Ordinary search terms keep their original case and spacing.

On a redirect to a detail page, the client checks the site and resource URL. Both the displayed
info hash and the magnet link's ``xt`` parameter must identify the requested torrent. The sites
can redirect before applying your search options, so the client then checks the category
and filter itself. A parent category includes all of its subcategories. ``TRUSTED_ONLY``
excludes untrusted hits and ``NO_REMAKES`` excludes remakes.

.. code-block:: python

    from pynyaasi.nyaasi import NyaaSiClient, CategoryType

    digest = '6869cfa3a7c03e41d7004205deca7e6bf62630c6'
    client = NyaaSiClient()
    hits = list(client.iter_items(digest + '\n', category=CategoryType.ANIME))
    excluded = list(client.iter_items(digest, category=CategoryType.AUDIO))

This resource is in the Raw subcategory of Anime. The first search yields one
:class:`~pynyaasi.client.client.ListItem`. The second yields no items. An excluded result
still has to pass the identity checks.

The search starts when you read the first item. The client follows the redirect once and does
not fetch the detail page again or request page two. An explicit later page (``page=2`` or
``from_page=2``) still makes a request and gives no items if the site repeats the verified hit.
An unexpected redirect raises :class:`~pynyaasi.client.client.NyaaParseError`. If the site
serves an ordinary results table, normal pagination applies.

Recognising incomplete results
------------------------------

The sites can show a ``No results found`` heading or an empty results table with a ``Name``
column. Both end a search normally. A maintenance page, a heading that conflicts with
visible results or an unreadable table can also arrive with HTTP status 200. In these
cases the client raises
:class:`~pynyaasi.client.client.NyaaParseError`. Catch it around the iteration so that a
later failure cannot leave you treating a partial search as complete.

.. code-block:: python

    from pynyaasi.client import NyaaParseError
    from pynyaasi.nyaasi import NyaaSiClient

    try:
        items = list(NyaaSiClient().iter_items('fire force'))
    except NyaaParseError as error:
        print(error.site, error.page, error.reason)
        raise

The exception includes the site, the operation (``search`` or ``get_resource``), a reason,
the search page number (``page``) and the resource ID (``resource_id``) when known.
A redirected search can have both a page number and a resource ID. A direct detail lookup
has no page number. If a detail request redirects to another site or ID, the error records
the ID you requested. HTTP errors such as a missing resource still raise ``requests.HTTPError``.

.. _site-limits:

Limits of the sites
--------------------------

The sites do not serve every result of a search. The limits depend on the query.

* A keyword search returns at most **1000** results (13 pages of 75 results, plus 25 on page 14).
  Later page numbers can return the last page again.
* Browsing without a keyword serves up to **100 pages** of 75 results.
  At that limit the site answers the next request with a 403.

When browsing a specific category without keywords, ``iter_items`` can finish earlier.
If the navigation marks the requested page as the last one before page 100, the client
yields the remaining results and stops. For example, ``list(client.iter_items(category='6_1', filter='2'))``
can finish on the first page. A short page can still have a next link.

The requested page number, earlier links and disabled next arrow must agree.
A ``rel="next"`` link in the document head, a stray page number in the navigation or
an inconsistent previous link leaves the end uncertain. The client keeps paging in
these cases and any 404 reaches the caller. The same applies if the navigation is missing.

If you override ``iter_items_by_page``, you can delegate to the base method with the same
arguments and transform the rows. For example, yielding ``dataclasses.replace(item, title=item.title.strip())``
preserves the stopping behaviour for category listings and exact hash matches.

The sites also disable the next button at the 100-page limit. There the client still
requests page 101 to check the reason for the refusal.

``iter_items`` yields each torrent ID at most once. It also stops when a page adds no new results or when
an automatic request receives a 403 with the site's page-limit message. A different 403
raises ``requests.HTTPError``, even after earlier results. If you explicitly request the
forbidden page with ``iter_items(from_page=101)`` or ``iter_items_by_page(page=101)``, the
error also propagates.

Results can move between pages while you browse. Removing duplicate IDs cannot recover
a row that moved to an earlier page before you saw it. To narrow a large result set, use
a category, a filter or a more precise keyword.

Comparing sizes
-------------------

Use ``sorted(items, key=lambda item: item.size)`` to sort results you have already fetched.
The same key works with ``min`` and ``max``. A :class:`~pynyaasi.client.size.SizeProxy`
compares displayed sizes in bytes, so equivalent units tie and sorting preserves their input order.

Use the same key on a directory to compare its immediate children. A folder containing only
a ``14 Bytes`` file compares equal in size to that file, even when the formatter shows
``14.0 Byte`` or ``14.0 B``. A folder containing only zero-byte files compares equal to
``SizeProxy('0 Bytes')``.

.. doctest::

    >>> from pynyaasi.client import SizeProxy
    >>> sizes = [SizeProxy('1 GiB'), SizeProxy('512 MiB'), SizeProxy('1024 MiB')]
    >>> [s.raw for s in sorted(sizes)]
    ['512 MiB', '1 GiB', '1024 MiB']
    >>> sizes[0] == sizes[2]
    True
    >>> 0 < sizes[1] < '1 GiB'
    True

Use a size string or a numeric byte count as a threshold with ``<``, ``<=``, ``>`` or ``>=``.
For equality, compare two proxies. For example, ``SizeProxy('1 KiB') == 1024`` and
``SizeProxy('1 KiB') == '1 KiB'`` are both false. The original text remains available in
``raw``. Changing it updates subsequent comparisons, so a proxy cannot be a set member or dictionary key.

Converting displayed sizes to bytes
---------------------------------------

Use ``item.size.bytes`` or ``int(item.size)`` on a search result, resource, file or folder.
Both read the current display text without a network request. The ``bytes`` property is read-only.
Changing ``raw`` updates the next conversion. Invalid size text raises ``ValueError`` when converted.

.. doctest::

    >>> from pynyaasi.client import Directory, File, SizeProxy
    >>> size = SizeProxy('1.0 GiB')
    >>> size.bytes, int(size), int(SizeProxy('1024 MiB'))
    (1073741824, 1073741824, 1073741824)
    >>> size.raw
    '1.0 GiB'
    >>> int(SizeProxy('1 Byte')), int(SizeProxy('1.2 KiB'))
    (1, 1229)
    >>> folder = Directory('folder', [File('a', '1024 Bytes'), File('b', '513 Bytes')])
    >>> sum(int(file.size) for file in folder)
    1537
    >>> folder.size.raw
    '1.5 KiB'
    >>> folder.size.bytes
    1536

The converter rounds fractional bytes to the nearest integer. The site can round the resource total
and the individual file sizes separately. A folder adds up the displayed sizes of all its files,
then rounds the total for display. Nesting files in subfolders leaves that total unchanged.

To skip the folder's final rounding step, walk the tree and add only the file sizes.
For a resource, first check that ``resource.directory_tree is not None``.

.. doctest::

    >>> from pynyaasi.client import Directory, File
    >>> def file_bytes(node):
    ...     if node.is_folder:
    ...         return sum(file_bytes(child) for child in node)
    ...     return node.size.bytes
    >>> sub = Directory('sub', [File('x', '1 KiB'), File('y', '513 Bytes')])
    >>> root = Directory('root', [sub, File('z', '51 Bytes')])
    >>> file_bytes(root), root.size.raw, root.size.bytes
    (1588, '1.6 KiB', 1638)

Here the file labels add up to 1,588 bytes. The folder displays ``1.6 KiB``, which converts to 1,638 bytes.
Exact lengths require the original file metadata.
