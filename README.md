# pynyaasi

[![PyPI](https://img.shields.io/pypi/v/pynyaasi)](https://pypi.org/project/pynyaasi/)
![PyPI - Python Version](https://img.shields.io/pypi/pyversions/pynyaasi)
![Loc](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/narugo1992/98f4fbc161c1f159764420446bd5b4e8/raw/loc.json)
![Comments](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/narugo1992/98f4fbc161c1f159764420446bd5b4e8/raw/comments.json)

[![Code Test](https://github.com/narugo1992/pynyaasi/workflows/Code%20Test/badge.svg)](https://github.com/narugo1992/pynyaasi/actions?query=workflow%3A%22Code+Test%22)
[![Package Release](https://github.com/narugo1992/pynyaasi/workflows/Package%20Release/badge.svg)](https://github.com/narugo1992/pynyaasi/actions?query=workflow%3A%22Package+Release%22)
[![codecov](https://codecov.io/gh/narugo1992/pynyaasi/branch/main/graph/badge.svg?token=XJVDP4EFAT)](https://codecov.io/gh/narugo1992/pynyaasi)
[![Documentation Status](https://readthedocs.org/projects/pynyaasi/badge/?version=latest)](https://pynyaasi.readthedocs.io/en/latest/?badge=latest)

![GitHub Org's stars](https://img.shields.io/github/stars/narugo1992)
[![GitHub stars](https://img.shields.io/github/stars/narugo1992/pynyaasi)](https://github.com/narugo1992/pynyaasi/stargazers)
[![GitHub forks](https://img.shields.io/github/forks/narugo1992/pynyaasi)](https://github.com/narugo1992/pynyaasi/network)
![GitHub commit activity](https://img.shields.io/github/commit-activity/m/narugo1992/pynyaasi)
[![GitHub issues](https://img.shields.io/github/issues/narugo1992/pynyaasi)](https://github.com/narugo1992/pynyaasi/issues)
[![GitHub pulls](https://img.shields.io/github/issues-pr/narugo1992/pynyaasi)](https://github.com/narugo1992/pynyaasi/pulls)
[![Contributors](https://img.shields.io/github/contributors/narugo1992/pynyaasi)](https://github.com/narugo1992/pynyaasi/graphs/contributors)
[![GitHub license](https://img.shields.io/github/license/narugo1992/pynyaasi)](https://github.com/narugo1992/pynyaasi/blob/master/LICENSE)

Python client for [nyaa.si](https://nyaa.si) and [sukebei.nyaa.si](https://sukebei.nyaa.si)

## Installation

Install from PyPI with Python 3.8 or later.

```shell
python -m pip install pynyaasi
```

If you pin dependencies, the default session needs urllib3 1.26.0 or later on
Python 3.8–3.11 and 1.26.5 or later on Python 3.12+. For urllib3 2.x, use a
compatible version of Requests starting with 2.30.
See [Installation](https://pynyaasi.readthedocs.io/en/latest/tutorials/installation/index.html)
for a check that creates both clients' sessions without contacting either site.

Starting with 0.3.0, the wheel and source distribution include inline types.
With either client, a type checker can infer `ListItem` from a search and
`ResourceItem` from a detail lookup. See [Type checking search results](https://pynyaasi.readthedocs.io/en/latest/tutorials/item_fields/index.html#typed-results)
for handling optional fields without losing zero counts or single-file results.

**Before upgrading to 0.3.0**, change visibility checks from `item.is_batch` to
`item.is_hidden`. This works on 0.2.1. Version 0.3.0 removes the old name from
`ListItem` and `ResourceItem`. The flag cannot identify a complete series.
See the [migration guide](https://pynyaasi.readthedocs.io/en/latest/tutorials/item_fields/index.html#visibility-migration).

## Quick Start

Import `CategoryType` and `FilterType` from the same module as your client. The code `'1_4'` means
`ANIME_RAW` on nyaa.si and `ART_MANGA` on sukebei.nyaa.si. When iteration starts, a member from the
other site raises `TypeError` before any request. A name such as `'Anime Raw'` or an explicit code
such as `'1_4'` is looked up on the selected site. An unknown string raises `ValueError`.

Starting with 0.3.0, both list and detail results include the site's code in `category_raw`.
If the site adds a category, the client returns the item with `category=None`, emits
`pynyaasi.client.NyaaFormatWarning` and continues. Use `item.category_raw` wherever you
previously stored `item.category.value`. See [Category codes and warnings](https://pynyaasi.readthedocs.io/en/latest/tutorials/item_fields/index.html#category-codes)
to turn format warnings into exceptions while reading results.

In 0.3.0, `seeders`, `leechers` and `downloads` on both result types and `comments` on
`ListItem` can be `None`. A disabled statistic or a recognised placeholder emits
`NyaaFormatWarning` for that field. An ordinary row without a comment link still
has `comments == 0`. Use `if item.seeders is not None` to keep real zeroes.
See [Unavailable counts](https://pynyaasi.readthedocs.io/en/latest/tutorials/item_fields/index.html#unavailable-counts)
for sorting, totals and JSON.

Both clients accept a hexadecimal or Base32 info hash in either case, including a hash copied
with a trailing newline. Ordinary search terms keep their original spacing. If the site redirects
straight to a detail page, the client verifies the page and magnet link, then checks the category
and filter. A matching hit yields one `ListItem`. An excluded hit yields none. Neither case needs
a second page. Both detail lookups and hash hits ignore unrelated notice panels and
report conflicting resource panels as `NyaaParseError`. Download links must point to the
same site and resource ID. Check `torrent_download_url is not None` before using a URL
because some resources have only a magnet link.

In 0.3.0, check `resource.information is None` for an omitted Information field.
An empty string and literal text such as `No information.` are preserved. A missing
Information pair or an extra, unambiguous detail label emits `NyaaFormatWarning`.
See [Detail fields and text](https://pynyaasi.readthedocs.io/en/latest/tutorials/item_fields/index.html#detail-text).

A search with no matches yields no items. If a successful response contains an unexpected
page or an unverified redirect, both clients raise `pynyaasi.client.NyaaParseError`. This can
happen after earlier results have already been yielded. Check `error.page` for a search or
`error.resource_id` for a detail lookup.

When you browse a specific category without keywords, `iter_items()` yields the entire
last page and stops if the navigation confirms the end before page 100. A short page
or a disabled arrow alone is inconclusive. If the page also advertises a next link,
the client keeps paging. An unavailable starting page or a 404 on the next request
raises `requests.HTTPError`.

`iter_items()` stops at a 403 only when it receives the site's page-limit message while
advancing automatically. Other refusals raise `requests.HTTPError`, including a 403 on
the first page you request.

Titles, file names and directory names keep their internal spaces. A detail lookup and
a matching hash search read the title from the same heading.

### nyaa.si

```python
from pynyaasi.client import SortBy
from pynyaasi.nyaasi import NyaaSiClient, CategoryType

# create nyaa.si client
client = NyaaSiClient()

# The iterator fetches more pages on demand and skips IDs it has already yielded.
for item in client.iter_items('fire force'):
    print(item.id, item.category_raw, item.comments)

# Sample rows from an earlier search. The results and counters change over time.
# 1726561 3_1 2
# 1724856 3_1 1
# 1706354 1_3 0
# ...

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
print(resource.magnet_url)  # magnet:?xt=urn:btih:6869cfa3a7c03e41d7004205deca7e6bf62630c6&dn=%5BAI-Raws%5D%20%E7%82%8E%E7%82%8E%E3%83%8E%E6%B6%88%E9%98%B2%E9%9A%8A%20%2F%20Fire%20Force%20S1%20BDRip%201080p%20MKV&tr=http%3A%2F%2Fnyaa.tracker.wf%3A7777%2Fannounce&tr=udp%3A%2F%2Fopen.stealth.si%3A80%2Fannounce&tr=udp%3A%2F%2Ftracker.opentrackr.org%3A1337%2Fannounce&tr=udp%3A%2F%2Fexodus.desync.com%3A6969%2Fannounce&tr=udp%3A%2F%2Ftracker.torrent.eu.org%3A451%2Fannounce
print(resource.torrent_download_url)  # https://nyaa.si/download/1639366.torrent
print(resource.seeders)  # 1 (may be different when you run yourself)
print(resource.leechers)  # 1 (may be different when you run yourself)
print(resource.downloads)  # 226 (may be different when you run yourself)
print(resource.submitter)  # Anonymous

# A single file is a valid root with no children.
tree = resource.directory_tree
if tree is not None:
    print(tree)
else:
    print(resource.file_list_unavailable_reason)
# [AI-Raws][Fire Force] [folder, 20.6 GiB]
# ├── [AI-Raws] 炎炎の消防隊 #01 (BD HEVC 1920x1080 yuv444p10le FLAC)[00359E87].mkv [file, 1.1 GiB]
# ├── [AI-Raws] 炎炎の消防隊 #02 (BD HEVC 1920x1080 yuv444p10le FLAC)[DAC5E163].mkv [file, 807.8 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #03 (BD HEVC 1920x1080 yuv444p10le FLAC)[ED84DE60].mkv [file, 1.1 GiB]
# ├── [AI-Raws] 炎炎の消防隊 #04 (BD HEVC 1920x1080 yuv444p10le FLAC)[4D006A6F].mkv [file, 935.0 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #05 (BD HEVC 1920x1080 yuv444p10le FLAC)[25ACB9BA].mkv [file, 789.5 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #06 (BD HEVC 1920x1080 yuv444p10le FLAC)[ABE87DE7].mkv [file, 1.1 GiB]
# ├── [AI-Raws] 炎炎の消防隊 #07 (BD HEVC 1920x1080 yuv444p10le FLAC)[BD4F5594].mkv [file, 956.5 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #08 (BD HEVC 1920x1080 yuv444p10le FLAC)[62C1CD6B].mkv [file, 828.8 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #09 (BD HEVC 1920x1080 yuv444p10le FLAC)[917EA0CE].mkv [file, 922.5 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #10 (BD HEVC 1920x1080 yuv444p10le FLAC)[B310DA52].mkv [file, 656.0 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #11 (BD HEVC 1920x1080 yuv444p10le FLAC)[7DB51188].mkv [file, 671.2 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #12 (BD HEVC 1920x1080 yuv444p10le FLAC)[5B313F70].mkv [file, 718.8 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #13 (BD HEVC 1920x1080 yuv444p10le FLAC)[B0A57086].mkv [file, 737.4 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #14 (BD HEVC 1920x1080 yuv444p10le FLAC)[205D3328].mkv [file, 1017.5 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #15 (BD HEVC 1920x1080 yuv444p10le FLAC)[F938397F].mkv [file, 874.5 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #16 (BD HEVC 1920x1080 yuv444p10le FLAC)[635E0F84].mkv [file, 845.5 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #17 (BD HEVC 1920x1080 yuv444p10le FLAC)[62A10712].mkv [file, 828.2 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #18 (BD HEVC 1920x1080 yuv444p10le FLAC)[9EE1364F].mkv [file, 832.4 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #19 (BD HEVC 1920x1080 yuv444p10le FLAC)[30EB7A35].mkv [file, 852.6 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #20 (BD HEVC 1920x1080 yuv444p10le FLAC)[075B7425].mkv [file, 838.2 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #21 (BD HEVC 1920x1080 yuv444p10le FLAC)[A92DBA56].mkv [file, 748.0 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #22 (BD HEVC 1920x1080 yuv444p10le FLAC)[43A840DC].mkv [file, 820.5 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #23 (BD HEVC 1920x1080 yuv444p10le FLAC)[4185E25F].mkv [file, 829.0 MiB]
# ├── [AI-Raws] 炎炎の消防隊 #24 (BD HEVC 1920x1080 yuv444p10le FLAC)[2B28C1FE].mkv [file, 851.3 MiB]
# ├── [AI-Raws] 炎炎の消防隊 ノンクレジットED (BD HEVC 1920x1080 yuv444p10le FLAC)[797400C4].mkv [file, 102.5 MiB]
# ├── [AI-Raws] 炎炎の消防隊 ノンクレジットED2 (BD HEVC 1920x1080 yuv444p10le FLAC)[40B0883F].mkv [file, 58.6 MiB]
# ├── [AI-Raws] 炎炎の消防隊 ノンクレジットOP (BD HEVC 1920x1080 yuv444p10le FLAC)[1B2232B5].mkv [file, 113.4 MiB]
# └── [AI-Raws] 炎炎の消防隊 ノンクレジットOP2 (BD HEVC 1920x1080 yuv444p10le FLAC)[B452057F].mkv [file, 78.5 MiB]

```

Use `tree is not None` to check whether the site supplied a file list. Both a single file
and an empty folder evaluate to false. In 0.3.0 an omitted list has a
`file_list_unavailable_reason` of `'unavailable'` or `'too_many_files'`. A damaged
list raises `NyaaParseError`. See [Files and folders](https://pynyaasi.readthedocs.io/en/latest/tutorials/item_fields/index.html#files-and-folders)
for an example that handles both.

Both list and detail items keep the upload instant in `timestamp` (Unix seconds).
Starting with 0.3.0, use the read-only `datetime_utc` property for a timezone-aware
UTC datetime when comparing uploads or calculating elapsed time. For local display,
`datetime` uses the host's time zone and `time` gives its ISO 8601 representation.
For example, a host set to `Asia/Shanghai` displays `1676778484` as
`2023-02-19T11:48:04+08:00`.

See the [NyaaSiClient API](https://pynyaasi.readthedocs.io/en/latest/api_doc/nyaasi/client.html#pynyaasi.nyaasi.client.NyaaSiClient).

### sukebei.nyaa.si

Use `SukebeiClient` with the categories from `pynyaasi.sukebei`.

```python
from pynyaasi.client import SortBy
from pynyaasi.sukebei import SukebeiClient, CategoryType

# create sukebei.nyaa.si client
client = SukebeiClient()

# search resource on sukebei.nyaa.si
for item in client.iter_items('euphoria'):
    print(item)

# Search the Art - Anime category and sort by comment count.
for item in client.iter_items('euphoria', category=CategoryType.ART_ANIME, sort_by=SortBy.COMMENTS):
    print(item)

# get resource on sukebei.nyaa.si with id
resource = client.get_resource(3973877)
```

See the [SukebeiClient API](https://pynyaasi.readthedocs.io/en/latest/api_doc/sukebei/client.html#pynyaasi.sukebei.client.SukebeiClient).

### Comparing sizes

Use `sorted(items, key=lambda item: item.size)` to sort results you already have.
Sizes with the same byte value keep their input order and original display text.
You can also sort the files and folders in a directory by `node.size`, including
folders smaller than 1 KiB.

```python
from pynyaasi.client import SizeProxy

sizes = [SizeProxy('1 GiB'), SizeProxy('512 MiB'), SizeProxy('1024 MiB')]
assert [s.raw for s in sorted(sizes)] == ['512 MiB', '1 GiB', '1024 MiB']
assert sizes[0] == sizes[2]
assert sizes[1] < '1 GiB'
assert sizes[0].bytes == int(sizes[2]) == 1073741824
```

Use `item.size.bytes` or `int(item.size)` for the byte count represented by the displayed size.
The site rounds sizes, so this count is an estimate. A folder's displayed size can also differ
from the sum of its files.
