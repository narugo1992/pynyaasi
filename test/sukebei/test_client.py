from itertools import islice

import pytest
import requests
from pyquery import PyQuery as pq

from pynyaasi.client import Directory, File, SortBy, Order
from pynyaasi.sukebei import CategoryType, FilterType, SUKEBEI_ENDPOINT
from pynyaasi.utils import get_session
from test.testings.checks import check_list, check_resource, check_sorted, check_category, check_size_order
from test.testings.observations import check_browse_limit, check_search_end, check_search_limit

# a search with few results: a small page, but still enough rows to see the order
_QUERY = 'euphoria'
_QUERY_CATEGORY = CategoryType.ART_DOUJINSHI
# 171 results, i.e. three pages
_MULTI_PAGES_CATEGORY = CategoryType.ART_ANIME


@pytest.fixture()
def dir_1():
    return Directory("FC2-PPV-3861736", [
        File(
            "AV\u5927\u5e73\u53f0-\u4e2d\u6587\u5b57\u5e55,\u6210\u4eba\u5f71\u7247,AV,\u56fd\u4ea7,\u7dda\u4e0a\u770b.url",
            "118 Bytes"),
        File("FC2-PPV-3861736-D.jpg", "217.9 KiB"),
        File("FC2-PPV-3861736-SP.mp4", "13.1 MiB"),
        File("FC2-PPV-3861736.jpg", "37.3 KiB"),
        File("FC2-PPV-3861736_1.mp4", "1.2 GiB"),
        File("FC2-PPV-3861736_2.mp4", "232.7 MiB"),
        File(
            "\u221e GAMES \u6781\u9650\u65e0\u7801\u624b\u6e38\u4efb\u60a8\u9009!\u8bf7\u4e0a  atv89.com.url",
            "116 Bytes"),
        File(
            "\u2605\u6700\u5f3a\u795e\u4f5c-\u661f\u795e\u5c11\u5973 ! \u516b\u79cdR18\u73a9\u6cd5\uff0c\u6ee1\u8db3\u4f60\u5bf9\u795e\u754c\u7684\u6b32\u671b~.url",
            "119 Bytes"),
        File(
            "\u300a\u4e09\u56fd\u5fd7H\u7248\u300b\u7eb5\u6b32\u540e\u5bab\u82b1\u56ed,\u4fb5\u7565\u4e71\u4e16\u4f73\u4eba~.url",
            "119 Bytes"),
        File(
            "\u300a\u5929\u4f7f\u8a08\u5283\u306e\u9006\u8972\u300b\u6e38\u620f\u653b\u7565+\u9650\u65f6\u5151\u6362\u7801 op666.txt",
            "829 Bytes"),
        File(
            "\u300a\u6597\u7f57\u5927\u9646S\u7248\u300b\u5c0f\u821e\u5f52\u6765(\u54e5~\u6765\u64cd\u6211\u5427).url",
            "118 Bytes"),
        File(
            "\u3010\u5168\u65b0\u624b\u6e38\u3011\u6211\u7684\u4eba\u5de5\u5c11\u5973 ! \u4e3a\u60a8\u8ba2\u5236\u4eba\u5de5\u667a\u80fd\uff0c\u7b49\u5f85\u4e3b\u4eba\u7684\u4f7f\u7528~.url",
            "119 Bytes"),
        File(
            "\u3010\u626b\u7801\u514d\u8d39\u73a9\u3011\u5947\u8ff9\u5c11\u5973-\u6deb\u840c\u5c11\u5973\u732e\u8eab\u62b5\u6297.gif",
            "1.7 MiB"),
        File(
            "\u3010\u626b\u7801\u514d\u8d39\u73a9\u3011\u5973\u795e\u7981\u4e66-\u732e\u796d\u8089\u4f53,\u8c03\u6559\u8272\u60c5\u9b54\u5973.gif",
            "1.5 MiB"),
        File(
            "\u3010\u6781\u54c1\u8272\u6e38\u3011\u5973\u7687\u8c03\u6559\u624b\u518c \u79d8\u871c\u64cd\u7ec3,\u4e8c\u6b21\u5143\u89d2\u8272\u80b2\u6210\u591a\u4eba\u6218\u7565.url",
            "120 Bytes"),
        File(
            "\uff20 \u706b\u71b1\u62db\u5546\u3002\u7247\u5934\u5e7f\u544a\u3002\u6c34\u5370\u5ba3\u4f20 \uff20.txt",
            "87 Bytes")
    ])


@pytest.fixture()
def dir_2():
    return Directory("Tina mercenaire de l'espace - French [DVDFRA] -LTPD",
                     [File("TINA.iso", "2.3 GiB")])


@pytest.mark.unittest
class TestSukebeiClient:
    def test_get_resource_1(self, client, text_aligner, dir_1, dir_2, site_responses):
        resource = client.get_resource(3981804)

        assert resource.id == 3981804
        assert resource.category == CategoryType.REAL_LIFE_VIDEOS
        assert resource.title == "FC2-PPV-3861736 \u72ed\u3059\u304e\u308b\u8d85\u540d\u5668\u306b\u5927\u304d\u306a\u8089\u68d2\u3010\u9ad8\u6e05\u65e0\u7801\u3011"
        assert resource.information == "http://jpgm.cc"
        assert resource.torrent_download_url == "https://sukebei.nyaa.si/download/3981804.torrent"
        assert resource.magnet_url == "magnet:?xt=urn:btih:2747c438c89cfe2c78102efb9128a1c0e43f1e35&dn=FC2-PPV-3861736%20%E7%8B%AD%E3%81%99%E3%81%8E%E3%82%8B%E8%B6%85%E5%90%8D%E5%99%A8%E3%81%AB%E5%A4%A7%E3%81%8D%E3%81%AA%E8%82%89%E6%A3%92%E3%80%90%E9%AB%98%E6%B8%85%E6%97%A0%E7%A0%81%E3%80%91&tr=http%3A%2F%2Fsukebei.tracker.wf%3A8888%2Fannounce&tr=udp%3A%2F%2Fopen.stealth.si%3A80%2Fannounce&tr=udp%3A%2F%2Ftracker.opentrackr.org%3A1337%2Fannounce&tr=udp%3A%2F%2Fexodus.desync.com%3A6969%2Fannounce&tr=udp%3A%2F%2Ftracker.torrent.eu.org%3A451%2Fannounce"
        assert resource.size_raw == "1.4 GiB"
        assert resource.timestamp == 1697708504
        assert resource.is_trusted == False
        assert resource.is_remake == False
        assert resource.is_hidden is False
        assert resource.info_hash.lower() == "2747c438c89cfe2c78102efb9128a1c0e43f1e35"
        assert resource.submitter == "XIAOW114514"
        assert resource.submitter_url == "https://sukebei.nyaa.si/user/XIAOW114514"
        text_aligner.assert_equal(
            resource.description_md,
            """
            ![A7jqHp.jpg](https://qpic.ws/images/2023/10/19/A7jqHp.jpg)
            """
        )

        assert resource.directory_tree == dir_1
        assert resource.directory_tree != dir_2
        check_resource(resource, SUKEBEI_ENDPOINT, CategoryType, site_responses)

    def test_get_resource_2(self, client, text_aligner, dir_1, dir_2, site_responses):
        resource = client.get_resource(3973877)

        assert resource.id == 3973877
        assert resource.category == CategoryType.ART_ANIME
        assert resource.title == "Tina mercenaire de l'espace - French [DVDFRA] -LTPD"
        assert resource.information == "No information."
        assert resource.torrent_download_url == "https://sukebei.nyaa.si/download/3973877.torrent"
        assert resource.magnet_url == "magnet:?xt=urn:btih:30f5d735857b5e38c0bc05cf93c02e5da95a7504&dn=Tina%20mercenaire%20de%20l%27espace%20-%20French%20%5BDVDFRA%5D%20-LTPD&tr=http%3A%2F%2Fsukebei.tracker.wf%3A8888%2Fannounce&tr=udp%3A%2F%2Fopen.stealth.si%3A80%2Fannounce&tr=udp%3A%2F%2Ftracker.opentrackr.org%3A1337%2Fannounce&tr=udp%3A%2F%2Fexodus.desync.com%3A6969%2Fannounce&tr=udp%3A%2F%2Ftracker.torrent.eu.org%3A451%2Fannounce"
        assert resource.size_raw == "2.3 GiB"
        assert resource.timestamp == 1696677898
        assert resource.is_trusted == False
        assert resource.is_remake == False
        assert resource.is_hidden is False
        assert resource.info_hash.lower() == "30f5d735857b5e38c0bc05cf93c02e5da95a7504"
        assert resource.submitter == "Anonymous"
        assert resource.submitter_url == None
        text_aligner.assert_equal(
            resource.description_md,
            """
        ![alt text](https://i.imgur.com/Uvevlnw.jpg)
        ![alt text](https://i.imgur.com/f5uSto2.jpg)
            """
        )

        tree = resource.directory_tree
        assert isinstance(tree, Directory)
        assert tree and len(tree) == 1
        assert isinstance(tree[0], File)
        assert tree != dir_1
        assert tree == dir_2
        check_resource(resource, SUKEBEI_ENDPOINT, CategoryType, site_responses)

    def test_get_resource_not_found(self, client):
        with pytest.raises(requests.HTTPError) as ei:
            client.get_resource(99999999)
        assert ei.value.response.status_code == 404

    def test_iter_items_by_page(self, client, site_responses):
        items = list(client.iter_items_by_page(_QUERY))
        assert len(items) == 75
        check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        # the site sorts by upload date, newest first, by default
        check_sorted(items, SortBy.DATE, Order.DESC)
        check_size_order(items)

    def test_iter_items_runs_out(self, client, site_responses):
        """A search which does not fill the last page ends by itself, each torrent is returned once."""
        items = list(client.iter_items(_QUERY, category=_MULTI_PAGES_CATEGORY))
        trace = check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        check_search_end(trace)
        check_category(items, _MULTI_PAGES_CATEGORY)

    def test_iter_items_nothing_found(self, client, site_responses):
        items = list(client.iter_items('zzqqxx_no_such_thing_8848_qwe'))
        assert items == []
        trace = check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        check_search_end(trace, empty=True)

    def test_iter_items_search_cut_off_at_1000(self, client, site_responses):
        """The site stops a search at 1000 results and then repeats the last page, the iteration must end."""
        # starts at the last full page: 75 results of page 13, 25 of page 14, then page 15 is page 14 again
        items = list(islice(client.iter_items('love', from_page=13), 500))
        trace = check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        check_search_limit(trace)

    def test_iter_items_browse_cut_off_at_page_100(self, client, site_responses):
        """Browsing without a keyword stops at page 100 and page 101 is forbidden, the iteration must end."""
        items = list(islice(client.iter_items(from_page=99), 500))
        trace = check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses[:-1])
        check_browse_limit(trace, site_responses[-1])

    def test_iter_items_first_page_forbidden(self, client):
        """A refusal of the page the caller asked for is an error, it is not the end of the results."""
        with pytest.raises(requests.HTTPError) as ei:
            list(client.iter_items(from_page=101))
        assert ei.value.response.status_code == 403

    def test_filter_no_remakes(self, client, site_responses):
        items = list(client.iter_items_by_page(filter=FilterType.NO_REMAKES))
        check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        assert len(items) == 75
        assert not any(item.is_remake for item in items)

    def test_filter_trusted_only(self, client, site_responses):
        items = list(client.iter_items_by_page(filter=FilterType.TRUSTED_ONLY))
        check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        assert items
        assert all(item.is_trusted for item in items)

    def test_category(self, client, site_responses):
        items = list(client.iter_items_by_page(_QUERY, category=_QUERY_CATEGORY))
        check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        assert items
        assert all(item.category == _QUERY_CATEGORY for item in items)

    @pytest.mark.parametrize('category', list(CategoryType), ids=lambda c: c.name)
    def test_every_category(self, client, category, site_responses):
        items = list(client.iter_items_by_page(_QUERY, category=category))
        check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        check_category(items, category)

    @pytest.mark.parametrize('order', list(Order), ids=lambda o: o.value)
    @pytest.mark.parametrize('sort_by', list(SortBy), ids=lambda s: s.value)
    def test_sort(self, client, sort_by, order, site_responses):
        items = list(client.iter_items_by_page(_QUERY, category=_QUERY_CATEGORY, sort_by=sort_by, order=order))
        assert len(items) > 1
        check_list(items, SUKEBEI_ENDPOINT, CategoryType, site_responses)
        check_sorted(items, sort_by, order)

    def test_enums_match_the_site(self):
        """The enums are generated by `make sync`, a failure here means that the site changed them."""
        page = pq(get_session().get(SUKEBEI_ENDPOINT).text)
        site_categories = {o.attr('value') for o in page('form select[name=c] option').items() if o.attr('value')}
        site_filters = {o.attr('value') for o in page('form select[name=f] option').items() if o.attr('value')}
        assert site_categories == {c.value for c in CategoryType}
        assert site_filters == {f.value for f in FilterType}
