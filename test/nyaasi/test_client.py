import datetime
from itertools import islice

import pytest
import requests
from pyquery import PyQuery as pq

from pynyaasi.client import Directory, SortBy, Order
from pynyaasi.nyaasi import CategoryType, FilterType, NYAASI_ENDPOINT
from pynyaasi.utils import get_session
from test.testings.checks import check_list, check_resource, check_sorted, check_category, check_size_order
from test.testings.observations import check_browse_limit, check_search_end, check_search_limit

# a search with few results: a small page, but still enough rows to see the order
_QUERY = 'fire force'
_QUERY_CATEGORY = CategoryType.ANIME_RAW
# 99 results, i.e. exactly two pages
_TWO_PAGES_QUERY = 'maiorita'
_TWO_PAGES_CATEGORY = CategoryType.ANIME_ENGLISH


@pytest.mark.unittest
class TestNyaasiClient:
    def test_get_resource_1(self, client, text_aligner, complex_dir, simple_dir, site_responses):
        resource = client.get_resource(1174590)

        assert resource.id == 1174590
        assert resource.category == CategoryType.ANIME_RAW
        assert resource.title == ('[Airota&VCB-Studio] Watashi ni Tenshi ga Maiorita! / '
                                  '私に天使が舞い降りた! 10-bit 1080p HEVC BDRip [Fin]')
        assert resource.information == 'https://vcb-s.com'
        assert resource.torrent_download_url == 'https://nyaa.si/download/1174590.torrent'
        assert (resource.magnet_url ==
                'magnet:?xt=urn:btih:16711e0fea5b6ffa47933a2dd3f856ac2c596a05&dn=%5BAirota%26VCB-Studio%5D%20Watashi'
                '%20ni%20Tenshi%20ga%20Maiorita%21%20%2F%20%E7%A7%81%E3%81%AB%E5%A4%A9%E4%BD%BF%E3%81%8C%E8%88%9E%E3'
                '%81%84%E9%99%8D%E3%82%8A%E3%81%9F%21%2010-bit%201080p%20HEVC%20BDRip%20%5BFin%5D&tr=http%3A%2F%2Fny'
                'aa.tracker.wf%3A7777%2Fannounce&tr=udp%3A%2F%2Fopen.stealth.si%3A80%2Fannounce&tr=udp%3A%2F%2Ftrack'
                'er.opentrackr.org%3A1337%2Fannounce&tr=udp%3A%2F%2Fexodus.desync.com%3A6969%2Fannounce&tr=udp%3A%2F'
                '%2Ftracker.torrent.eu.org%3A451%2Fannounce')
        assert resource.size_raw == '13.6 GiB'
        assert resource.timestamp == 1567920907
        assert resource.is_trusted == False
        assert resource.is_remake == False
        assert resource.is_hidden is False
        assert resource.info_hash.lower() == '16711e0fea5b6ffa47933a2dd3f856ac2c596a05'
        assert resource.submitter == 'VCB-Studio'
        assert resource.submitter_url == 'https://nyaa.si/user/VCB-Studio'
        text_aligner.assert_equal(
            resource.description_md,
            """
![image](http://img.2222.moe/images/2019/09/04/img.jpg)  
  

Watashi ni Tenshi ga Maiorita! / 私に天使が舞い降りた! BDRip  
10-bit 1080p HEVC + FLAC + AAC, MKV format. ~ 700 MB / EP.   

This project is in cooperation with Airota. Thanks to them for elaborating Chinese subtitles.
  
The Blu-ray of 'Watashi ni Tenshi ga Maiorita!' is of good quality without obvious artifacts. We only applied compensatory sharpening to improve the visual sharpness. The video is quite bitrate-saving due to the soft image. Therefore, rich details could be maintained even with such small file size. 
   
Please refer to "readme about WebP.txt" if you have trouble viewing WebP images.  
  

* * *

Comparison (right click on the image and open it in a new tab to see the full-size one)
Source________________________________________________Encode

[![](https://img.2222.moe/images/2019/09/02/178s.png)](https://img.2222.moe/images/2019/09/02/178.png) [![](https://img.2222.moe/images/2019/09/02/178s.png)](https://img.2222.moe/images/2019/09/02/178v.png)
[![](https://img.2222.moe/images/2019/09/02/3736s.png)](https://img.2222.moe/images/2019/09/02/3736.png) [![](https://img.2222.moe/images/2019/09/02/3736s.png)](https://img.2222.moe/images/2019/09/02/3736v.png)
[![](https://img.2222.moe/images/2019/09/02/4241s.png)](https://img.2222.moe/images/2019/09/02/4241.png) [![](https://img.2222.moe/images/2019/09/02/4241s.png)](https://img.2222.moe/images/2019/09/02/4241v.png)
[![](https://img.2222.moe/images/2019/09/02/4815s.png)](https://img.2222.moe/images/2019/09/02/4815.png) [![](https://img.2222.moe/images/2019/09/02/4815s.png)](https://img.2222.moe/images/2019/09/02/4815v.png)
[![](https://img.2222.moe/images/2019/09/02/5079s.png)](https://img.2222.moe/images/2019/09/02/5079.png) [![](https://img.2222.moe/images/2019/09/02/5079s.png)](https://img.2222.moe/images/2019/09/02/5079v.png)
[![](https://img.2222.moe/images/2019/09/02/8122s.png)](https://img.2222.moe/images/2019/09/02/8122.png) [![](https://img.2222.moe/images/2019/09/02/8122s.png)](https://img.2222.moe/images/2019/09/02/8122v.png)
[![](https://img.2222.moe/images/2019/09/02/28230s.png)](https://img.2222.moe/images/2019/09/02/28230.png) [![](https://img.2222.moe/images/2019/09/02/28230s.png)](https://img.2222.moe/images/2019/09/02/28230v.png)
[![](https://img.2222.moe/images/2019/09/02/29912s.png)](https://img.2222.moe/images/2019/09/02/29912.png) [![](https://img.2222.moe/images/2019/09/02/29912s.png)](https://img.2222.moe/images/2019/09/02/29912v.png)
"""
        )

        assert resource.size >= '10 GB'
        assert resource.size > '10 GB'
        assert resource.size <= '80 GB'
        assert resource.size < '80 GB'
        assert repr(resource.size) == '13.6 GiB'

        assert datetime.datetime.fromisoformat(resource.time).timestamp() == pytest.approx(1567920907.0)
        assert resource.datetime.timestamp() == pytest.approx(1567920907.0)

        assert resource.directory_tree == complex_dir
        assert resource.directory_tree != simple_dir
        check_resource(resource, NYAASI_ENDPOINT, CategoryType, site_responses)

    def test_get_resource_2(self, client, text_aligner, complex_dir, simple_dir, site_responses):
        resource = client.get_resource(1639366)

        assert resource.id == 1639366
        assert resource.category == CategoryType.ANIME_RAW
        assert resource.title == '[AI-Raws] 炎炎ノ消防隊 / Fire Force S1 BDRip 1080p MKV'
        assert resource.information == 'http://www.mahou-shoujo.moe/'
        assert resource.torrent_download_url == 'https://nyaa.si/download/1639366.torrent'
        assert (resource.magnet_url ==
                'magnet:?xt=urn:btih:6869cfa3a7c03e41d7004205deca7e6bf62630c6&dn=%5BAI-Raws'
                '%5D%20%E7%82%8E%E7%82%8E%E3%83%8E%E6%B6%88%E9%98%B2%E9%9A%8A%20%2F%20Fire%'
                '20Force%20S1%20BDRip%201080p%20MKV&tr=http%3A%2F%2Fnyaa.tracker.wf%3A7777%'
                '2Fannounce&tr=udp%3A%2F%2Fopen.stealth.si%3A80%2Fannounce&tr=udp%3A%2F%2Ft'
                'racker.opentrackr.org%3A1337%2Fannounce&tr=udp%3A%2F%2Fexodus.desync.com%3'
                'A6969%2Fannounce&tr=udp%3A%2F%2Ftracker.torrent.eu.org%3A451%2Fannounce')
        assert resource.size_raw == '20.6 GiB'
        assert resource.timestamp == 1676778484
        assert resource.is_trusted == False
        assert resource.is_remake == False
        assert resource.is_hidden is False
        assert resource.info_hash.lower() == '6869cfa3a7c03e41d7004205deca7e6bf62630c6'
        assert resource.submitter == 'Anonymous'
        assert resource.submitter_url is None
        text_aligner.assert_equal(
            resource.description_md,
            """
            #### No description.
            """
        )

        tree = resource.directory_tree
        assert isinstance(tree, Directory)
        assert tree and len(tree) == 28
        assert tree != complex_dir
        assert tree == simple_dir
        check_resource(resource, NYAASI_ENDPOINT, CategoryType, site_responses)

    def test_get_resource_without_directory_tree(self, client, site_responses):
        resource = client.get_resource(915257)

        assert resource.id == 915257
        assert resource.category == CategoryType.ANIME_ENGLISH
        assert resource.title == '[HorribleSubs] Barakamon (01-12) [1080p] (Unofficial Batch)'
        assert resource.information == 'http://horriblesubs.info/shows/barakamon/'
        assert resource.torrent_download_url is None
        assert resource.magnet_url.startswith('magnet:?xt=urn:btih:f56d7d17898e0f6f038b1b1eaa1cd0292a5cc235')
        assert resource.size_raw == '6.1 GiB'
        assert resource.timestamp == 1491613260
        assert resource.is_trusted is False
        assert resource.is_remake is False
        assert resource.is_hidden is False
        assert resource.info_hash.lower() == 'f56d7d17898e0f6f038b1b1eaa1cd0292a5cc235'
        assert resource.submitter == 'thedarkness000'
        assert resource.submitter_url == 'https://nyaa.si/user/thedarkness000'
        assert resource.directory_tree is None
        check_resource(resource, NYAASI_ENDPOINT, CategoryType, site_responses)

    def test_get_resource_not_found(self, client):
        with pytest.raises(requests.HTTPError) as ei:
            client.get_resource(99999999)
        assert ei.value.response.status_code == 404

    def test_iter_items_by_page(self, client, site_responses):
        items = list(client.iter_items_by_page(_QUERY))
        assert len(items) == 75
        check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        # the site sorts by upload date, newest first, by default
        check_sorted(items, SortBy.DATE, Order.DESC)
        check_size_order(items)

    def test_iter_items_two_pages(self, client, site_responses):
        items = list(islice(client.iter_items(_QUERY), 100))
        assert len(items) == 100
        check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses, limit=100)

    def test_iter_items_runs_out(self, client, site_responses):
        """A search which does not fill the last page ends by itself, each torrent is returned once."""
        items = list(client.iter_items(_TWO_PAGES_QUERY, category=_TWO_PAGES_CATEGORY))
        trace = check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        check_search_end(trace)
        check_category(items, _TWO_PAGES_CATEGORY)

    def test_iter_items_nothing_found(self, client, site_responses):
        items = list(client.iter_items('zzqqxx_no_such_thing_8848_qwe'))
        assert items == []
        trace = check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        check_search_end(trace, empty=True)

    def test_iter_items_search_cut_off_at_1000(self, client, site_responses):
        """The site stops a search at 1000 results and then repeats the last page, the iteration must end."""
        # starts at the last full page: 75 results of page 13, 25 of page 14, then page 15 is page 14 again
        items = list(islice(client.iter_items('one piece', from_page=13), 500))
        trace = check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        check_search_limit(trace)

    def test_iter_items_browse_cut_off_at_page_100(self, client, site_responses):
        """Browsing without a keyword stops at page 100 and page 101 is forbidden, the iteration must end."""
        items = list(islice(client.iter_items(from_page=99), 500))
        trace = check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses[:-1])
        check_browse_limit(trace, site_responses[-1])

    def test_iter_items_first_page_forbidden(self, client):
        """A refusal of the page the caller asked for is an error, it is not the end of the results."""
        with pytest.raises(requests.HTTPError) as ei:
            list(client.iter_items(from_page=101))
        assert ei.value.response.status_code == 403

    def test_filter_no_remakes(self, client, site_responses):
        items = list(client.iter_items_by_page(filter=FilterType.NO_REMAKES))
        check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        assert len(items) == 75
        assert not any(item.is_remake for item in items)

    def test_filter_trusted_only(self, client, site_responses):
        items = list(client.iter_items_by_page(filter=FilterType.TRUSTED_ONLY))
        check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        assert items
        assert all(item.is_trusted for item in items)

    def test_filter_by_name(self, client, site_responses):
        items = list(client.iter_items_by_page(filter='trusted_only'))
        check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        assert items
        assert all(item.is_trusted for item in items)

    def test_category(self, client, site_responses):
        items = list(client.iter_items_by_page(_QUERY, category=_QUERY_CATEGORY))
        check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        assert items
        assert all(item.category == _QUERY_CATEGORY for item in items)

    def test_invalid_category(self, client):
        with pytest.raises(ValueError):
            list(client.iter_items_by_page(category='NOT_A_CATEGORY'))

    @pytest.mark.parametrize('category', list(CategoryType), ids=lambda c: c.name)
    def test_every_category(self, client, category, site_responses):
        items = list(client.iter_items_by_page(_QUERY, category=category))
        check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        check_category(items, category)

    @pytest.mark.parametrize('order', list(Order), ids=lambda o: o.value)
    @pytest.mark.parametrize('sort_by', list(SortBy), ids=lambda s: s.value)
    def test_sort(self, client, sort_by, order, site_responses):
        items = list(client.iter_items_by_page(_QUERY, category=_QUERY_CATEGORY, sort_by=sort_by, order=order))
        assert len(items) > 1
        check_list(items, NYAASI_ENDPOINT, CategoryType, site_responses)
        check_sorted(items, sort_by, order)

    def test_enums_match_the_site(self):
        """The enums are generated by `make sync`, a failure here means that the site changed them."""
        page = pq(get_session().get(NYAASI_ENDPOINT).text)
        site_categories = {o.attr('value') for o in page('form select[name=c] option').items() if o.attr('value')}
        site_filters = {o.attr('value') for o in page('form select[name=f] option').items() if o.attr('value')}
        assert site_categories == {c.value for c in CategoryType}
        assert site_filters == {f.value for f in FilterType}
