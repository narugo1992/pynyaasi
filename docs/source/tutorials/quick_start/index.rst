Quick Start
===================

The examples below only show how the client is used, the documentation build does not talk to the sites.

nyaa.si
-------------------

.. code:: python

    from pynyaasi.client import SortBy
    from pynyaasi.nyaasi import NyaaSiClient, CategoryType

    # create nyaa.si client
    client = NyaaSiClient()

    # search resource on nyaa.si
    # NOTE: page is not necessary here, because `iter_items` grabs the next page
    #       once the items on the current page are all iterated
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
    print(resource.time)  # 2023-02-19T03:48:04+00:00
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

sukebei.nyaa.si
-------------------

``SukebeiClient`` works in the same way, with its own ``CategoryType``.

.. code:: python

    from pynyaasi.client import SortBy
    from pynyaasi.sukebei import SukebeiClient, CategoryType

    # create sukebei.nyaa.si client
    client = SukebeiClient()

    # search `euphoria`, art anime (no human porn) only, order by comments
    for item in client.iter_items('euphoria', category=CategoryType.ART_ANIME, sort_by=SortBy.COMMENTS):
        print(item)

    # get resource on sukebei.nyaa.si with id
    resource = client.get_resource(3973877)

Limits of the sites
--------------------------

The sites do not serve every result of a search, whatever the client asks for:

* a search with a keyword returns at most **1000** results (13 pages of 75 results, plus 25 on page 14);
  every page after the last one is the last page again;
* listing without a keyword (the home page, or one category) serves **100 pages**, i.e. 7500 results at most;
  page 101 answers ``403 FORBIDDEN``.

.. note::

    ``iter_items`` does not handle these two limits yet: it never ends on a search with more than 1000 results
    (`#4 <https://github.com/narugo1992/pynyaasi/issues/4>`_), and it raises ``requests.HTTPError`` when it runs
    into page 101 (`#5 <https://github.com/narugo1992/pynyaasi/issues/5>`_). Narrow the search with a category or
    a more precise keyword, or stop yourself with ``itertools.islice``, until these are fixed.
