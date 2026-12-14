from copy import deepcopy
from dataclasses import asdict, replace
from enum import Enum
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from lxml import html
from pyquery import PyQuery as pq

from pynyaasi.client import NyaaParseError
from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import create_session
from test.testings.listing import LISTING_HEADER
from test.testings.local_server import Reply


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,category,options,recorded_pages', [
    pytest.param(NyaaSiClient, '6_1', {}, [1], id='one-page'),
    pytest.param(SukebeiClient, '2_1', dict(from_page=20, sort_by='id', order='asc'), [20, 21], id='last-two-pages'),
])
def test_category_ends_without_requesting_a_missing_page(client_class, category, options, recorded_pages,
                                                         nyaa_record_mode):
    responses = []

    def record(response, **kwargs):
        responses.append(response)

    with create_session() as session:
        session.hooks['response'].append(record)
        items = client_class(session=session).iter_items(category=category, filter='2', **options)
        assert responses == []
        ids = [item.id for item in items]

    pages = [int(parse_qs(urlsplit(r.url).query)['p'][0]) for r in responses]
    assert pages == list(range(recorded_pages[0], pages[-1] + 1))
    if nyaa_record_mode == 'none':
        assert pages == recorded_pages

    # Read the IDs and next links directly from the responses, before deduplication.
    raw_ids = []
    for response in responses:
        assert response.status_code == 200
        listing = pq(response.text)
        links = listing('table.torrent-list tbody a[href^="/view/"]:not(.comments)')
        assert links
        raw_ids.extend(int(link.attr('href').split('/')[-1]) for link in links.items())
        assert bool(listing('nav a[rel="next"]')) == (response is not responses[-1])
    assert ids == list(dict.fromkeys(raw_ids))


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,category,quality,start', [
    (NyaaSiClient, '1_1', '0', 44), (SukebeiClient, '2_1', '2', 20),
])
def test_conflicting_navigation_on_real_pages(client_class, category, quality, start, local_server, category_last_page):
    # Capture both full responses unchanged. Only the loopback server sees an edited pager.
    start = category_last_page(client_class, category, quality, start + 1) - 1
    responses = []

    def record(response, **kwargs):
        responses.append(response)

    with create_session() as session:
        session.hooks['response'].append(record)
        client = client_class(session=session)
        options = dict(category=category, filter=quality, from_page=start)
        expected = [row.id for row in client.iter_items(**options)]

    first, last = responses
    document = html.fromstring(first.text)
    pager, = document.xpath('//ul[@class="pagination"]')
    target = pager[-1][0].get('href')
    assert parse_qs(urlsplit(target).query)['p'] == [str(start + 1)]
    assert pager[-2][0].text.strip() == str(start + 1)
    # Replace the last number and next link with the real disabled arrow from the following page.
    del pager[-2:]
    pager.append(html.fromstring(last.text).xpath('//ul[@class="pagination"]')[0][-1])

    class Client(client_class):
        __endpoint__ = local_server.url

    for location in ('head', 'nav', 'text'):
        page = deepcopy(document)
        nav, = page.xpath('//nav[ul[@class="pagination"]]')
        if location == 'text':
            nav[-1].tail = str(start + 1)
        else:
            parent = page.find('head') if location == 'head' else nav
            parent.append(html.Element('link', rel='alternate NEXT', href=target))
        local_server.script(Reply(body=html.tostring(page, encoding='unicode')), Reply(body=last.text), Reply(404))
        assert [row.id for row in Client().iter_items(**options)] == expected, location
        assert len(local_server.requests) == 2


_PREVIOUS = '<li class="disabled"><a href="#">«</a></li>'
_GAP = '<li class="disabled"><a href="#">…</a></li>'
_CURRENT = '<li class="active"><a href="#">{page} <span class="sr-only">(current)</span></a></li>'
_END = '<li class="disabled"><a href="#">»</a></li>'
_NEXT = '<li><a rel="next" href="/?p=2">»</a></li>'


def _navigation(page, forward=_END, previous=None):
    if previous is None:
        previous = _PREVIOUS if page == 1 else f'<li><a rel="prev" href="/?p={page - 1}">«</a></li>'
    controls = previous + _CURRENT.format(page=page) + forward
    return f'<div class="center"><nav><ul class="pagination">{controls}</ul></nav></div>'


def _page(ids, navigation):
    rows = ''.join(f"""
        <tr><td><a href="/?c=1_4">Raw</a></td><td colspan="2"><a href="/view/{i}" title="Item">Item</a></td>
        <td><a href="magnet:?xt=urn:btih:{'a' * 40}"><i class="fa-magnet"></i></a></td>
        <td>10 MiB</td><td data-timestamp="1676778484"></td><td>4</td><td>2</td><td>1</td></tr>""" for i in ids)
    return Reply(body=f"""<div class="container"><div class="table-responsive">
        <table class="torrent-list">{LISTING_HEADER}<tbody>{rows}</tbody></table>
        </div>{navigation}</div>""")


@pytest.fixture()
def client(local_server):
    class Client(NyaaSiClient):
        __endpoint__ = local_server.url

    with create_session(retries=0) as session:
        session.trust_env = False
        yield Client(session=session)


@pytest.mark.unittest
class TestCategoryPagination:
    def test_client_with_its_own_category_enum(self, local_server):
        class Category(Enum):
            ALL = '0_0'
            RAW = '1_4'

        class Client(NyaaSiClient):
            __endpoint__ = local_server.url
            __category_class__ = Category
            __default_category__ = Category.ALL

        local_server.script(_page([41], ''), _page([42], ''))
        assert [item.id for item in Client().iter_items()] == [41, 42]

    @pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
    def test_full_last_page(self, local_server, client_class):
        class Client(client_class):
            __endpoint__ = local_server.url

        local_server.script(_page(range(1, 76), _navigation(1)), Reply(404))
        items = Client().iter_items(category='1_0')
        assert [item.id for item in items] == list(range(1, 76))
        assert len(local_server.requests) == 1

    def test_short_page_and_overlap(self, local_server, client):
        local_server.script(_page([1], _navigation(1, _NEXT)), _page([1, 2, 3], _navigation(2)),
                            _page([4], _navigation(3)))
        items = client.iter_items(None, category='1_4')
        assert not local_server.requests
        assert next(items).id == 1
        assert len(local_server.requests) == 1
        assert [item.id for item in items] == [2, 3]
        assert len(local_server.requests) == 2

    @pytest.mark.parametrize('query,category,page', [
        ('', '0_0', 1), ('search', '1_4', 1), ('  ', '1_4', 1), ('', '1_4', 100),
    ])
    def test_other_limits_still_request_the_next_page(self, local_server, client, query, category, page):
        local_server.script(_page([42], _navigation(page)), Reply(403, body='Access denied'))
        items = client.iter_items(query, category=category, from_page=page)
        assert next(items).id == 42
        with pytest.raises(requests.HTTPError) as caught:
            next(items)
        assert caught.value.response.status_code == 403
        assert parse_qs(urlsplit(caught.value.response.url).query)['p'] == [str(page + 1)]

    @pytest.mark.parametrize('navigation', [
        pytest.param('', id='absent'),
        pytest.param('<aside></aside>' + _navigation(1), id='unrelated'),
        pytest.param(_navigation(1) * 2, id='multiple-bars'),
        pytest.param(_navigation(1, previous=''), id='incomplete-bar'),
        pytest.param(_navigation(1, previous='<li></li>'), id='empty-back-button'),
        pytest.param(_navigation(1, previous=_END), id='two-forward-buttons'),
        pytest.param(_navigation(1, previous=_PREVIOUS + _END), id='extra-forward-button'),
        pytest.param(_navigation(1, previous=_PREVIOUS.replace('disabled', 'available')), id='enabled-back-button'),
        pytest.param(_navigation(1, previous=_PREVIOUS + '<li>2</li><li><a href="#">…</a><a href="#">…</a></li>'),
                     id='missing-link-and-extra-link'),
        pytest.param(_navigation(1, previous=_PREVIOUS + '<li><a href="#"><span>2</span></a></li>'),
                     id='nested-higher-number'),
        pytest.param(_navigation(1, previous='<li><a href="#" rel="NoFollow NEXT">«</a></li>'), id='next-token'),
        pytest.param(_navigation(1, previous=_PREVIOUS.replace('#', '/?p=2&amp;p=1')), id='conflicting-targets'),
        pytest.param(_navigation(1, previous=_PREVIOUS.replace('#', '/other')), id='unknown-target'),
        pytest.param(_navigation(1, previous=_PREVIOUS.replace('href', 'rel="prev" href')), id='first-links-back'),
        pytest.param(_navigation(1, previous=_PREVIOUS + '<li><a href="#">…</a></li>'), id='enabled-gap'),
        pytest.param(_navigation(1, previous=_PREVIOUS + _GAP), id='gap-on-first-page'),
        pytest.param(_navigation(1).replace('class="active"', 'class="disabled active"'), id='disabled-current'),
        pytest.param(_navigation(1).replace('>1 <span', ' rel="prev">1 <span'), id='current-points-back'),
        pytest.param(_navigation(1).replace('1 <span', '1<span>2</span> <span'), id='split-page-number'),
        pytest.param(_navigation(1, _END.replace('href', 'rel="prev" href')), id='end-points-back'),
        pytest.param(_navigation(1).replace('»', '»</a><a href="#">2'), id='ambiguous-end'),
        pytest.param(_navigation(2, previous=_PREVIOUS), id='wrong-current-page'),
        pytest.param(_navigation(1, previous=_PREVIOUS + _CURRENT.format(page=1)), id='multiple-active'),
        pytest.param(_navigation(1, ''), id='missing-arrow'),
        pytest.param(_navigation(1, _PREVIOUS), id='back-arrow'),
        pytest.param(_navigation(1, _END.replace('»', '…')), id='ellipsis'),
        pytest.param(_navigation(1, _END.replace('#', '/?p=2')), id='working-arrow'),
        pytest.param(_navigation(1, _END + _NEXT), id='trailing-link'),
        pytest.param(_navigation(1, '<span>2</span>' + _END), id='unwrapped-page-number'),
        pytest.param(_navigation(1, '2' + _END), id='unexpected-text-between-controls'),
        pytest.param(_navigation(1, _END.replace('<a ', '<span>2</span><a ')), id='number-before-end-link'),
        pytest.param(_navigation(1, _END.replace('<a ', '2<a ')), id='text-before-end-link'),
        pytest.param(_navigation(1).replace('</nav>', '</nav>2'), id='number-beside-nav'),
        pytest.param(_navigation(1).replace('</nav>', '</nav><nav>2</nav>'), id='second-nav'),
        pytest.param(_navigation(1).replace('</nav>', '</nav></div><nav><ul class="pagination"></ul></nav><div>'),
                     id='separate-pager'),
        pytest.param(_navigation(1, previous=_PREVIOUS + '<li><a rel="next" href="/other">»</a></li>'), id='next-link'),
        pytest.param(_navigation(1, previous=_PREVIOUS + '<li><a href="#">2</a></li>'), id='higher-number'),
        pytest.param(_navigation(1, previous=_PREVIOUS.replace('#', '/?c=1_0&amp;p=2')), id='higher-target'),
    ])
    def test_uncertain_navigation_keeps_paging(self, local_server, client, navigation):
        local_server.script(_page([41], navigation), _page([42], ''))
        assert [item.id for item in client.iter_items(category='1_4')] == [41, 42]
        assert len(local_server.requests) == 3

    @pytest.mark.parametrize('previous', [
        pytest.param(_PREVIOUS, id='disabled'),
        pytest.param('<li><a rel="prev" href="#">«</a></li>', id='placeholder'),
        pytest.param('<li><a rel="prev" href="/?p=5">«</a></li>', id='skipped-page'),
        pytest.param('<li><a rel="prev" href="/?p=6&amp;p=">«</a></li>', id='duplicate-page'),
        pytest.param('<li><a rel="prev" href="#/?p=6">«</a></li>', id='fragment-only'),
        pytest.param('<li><a href="/?p=6">«</a></li>', id='missing-relation'),
        pytest.param('<li><a rel="prev" href="/?p=6">«</a></li><li><a href="/?p=2">1</a></li>',
                     id='mismatched-number'),
        pytest.param('<li><a rel="prev" href="/?p=6">«</a></li><li><a href="/?p=2">2</a></li>'
                     '<li><a href="/?p=1">1</a></li>', id='reversed-numbers'),
        pytest.param('<li><a rel="prev" href="/?p=6">«</a></li><li class="disabled"><a href="/?p=1">1</a></li>',
                     id='disabled-number'),
        pytest.param('<li><a rel="prev" href="/?p=6">«</a></li><li><a href="/?p=1">1</a></li>' + _GAP
                     + '<li><a href="/?p=2">2</a></li>', id='gap-between-neighbours'),
        pytest.param('<li><a rel="prev" href="/?p=6">«</a></li><li><a href="/?p=1">1</a></li>' + _GAP * 2
                     + '<li><a href="/?p=6">6</a></li>', id='repeated-gap'),
        pytest.param('<li><a rel="prev" href="/?p=6">«</a></li><li><a href="/?p=6">6</a></li>' + _GAP,
                     id='gap-before-current'),
    ])
    def test_inconsistent_earlier_links(self, local_server, client, previous):
        local_server.script(_page([41], _navigation(7, previous=previous)), Reply(404))
        items = client.iter_items(category='1_4', from_page=7)
        assert next(items).id == 41
        with pytest.raises(requests.HTTPError) as caught:
            next(items)
        assert caught.value.response.status_code == 404

    @pytest.mark.parametrize('navigation', [
        pytest.param('', id='missing'),
        pytest.param(_navigation(1, _NEXT), id='next-link'),
        pytest.param(_navigation(1).replace('</nav>', '<a rel="next" href="/?p=2">»</a></nav>'), id='outside-list'),
        pytest.param(_navigation(1).replace('</nav>', '<link rel="next" href="/?p=2"></nav>'), id='next-metadata'),
        pytest.param(_navigation(1).replace('</nav>', '2</nav>'), id='page-after-list'),
        pytest.param(_navigation(1).replace('<nav>', '<nav><span>2</span>'), id='page-before-list'),
    ])
    def test_continuation_failures(self, local_server, client, navigation):
        for status in [403, 404, 429, 500, 502, 503]:
            local_server.script(_page([42], navigation), Reply(status, body='refused'))
            items = client.iter_items(category='1_4')
            assert next(items).id == 42
            with pytest.raises(requests.HTTPError) as caught:
                next(items)
            assert caught.value.response.status_code == status
            assert caught.value.response.text == 'refused'
            assert len(local_server.requests) == 2

        local_server.script(_page([42], navigation), Reply(delay=2))
        client.timeout = 0.3
        items = client.iter_items(category='1_4')
        assert next(items).id == 42
        with pytest.raises(requests.Timeout):
            next(items)

    def test_explicit_not_found(self, local_server, client):
        local_server.script(Reply(404, body='not found'))
        for lookup in [lambda: list(client.iter_items_by_page(category='1_4', page=2)),
                       lambda: list(client.iter_items(category='1_4', from_page=2)),
                       lambda: client.get_resource(42)]:
            with pytest.raises(requests.HTTPError) as caught:
                lookup()
            assert caught.value.response.status_code == 404
            assert caught.value.response.text == 'not found'
        assert len(local_server.requests) == 3

    @pytest.mark.parametrize('rebuild', ['original', 'replacement', 'fields'])
    def test_forwarded_rows_keep_their_page(self, local_server, rebuild):
        class Forwarded(SukebeiClient):
            __endpoint__ = local_server.url

            def iter_items_by_page(self, *args, **kwargs):
                yield from super().iter_items_by_page(*args, **kwargs)

        class Filtered(Forwarded):
            def iter_items_by_page(self, *args, **kwargs):
                for item in super().iter_items_by_page(*args, **kwargs):
                    if item.id != 1:
                        if rebuild == 'replacement':
                            yield replace(item, title=item.title.upper())
                        elif rebuild == 'fields':
                            yield type(item)(**asdict(item))
                        else:
                            yield item

        local_server.script(_page([1, 2, 3], _navigation(1)), _page([4], _navigation(1, _NEXT)),
                            _page([5], _navigation(2)), Reply(404))
        client = Filtered()
        first, second = client.iter_items(category='1_4'), client.iter_items(category='1_0')
        assert next(first).id == 2
        assert next(second).id == 4
        assert [item.id for item in first] == [3]
        assert [item.id for item in second] == [5]
        assert len(local_server.requests) == 3

    @pytest.mark.parametrize('nested', ['other-query', 'other-client', 'walk'])
    def test_nested_page_lookups_do_not_stop_the_outer_walk(self, local_server, nested):
        class Other(NyaaSiClient):
            __endpoint__ = local_server.url

        class Client(Other):
            def iter_items_by_page(self, *args, **kwargs):
                rows = super().iter_items_by_page(*args, **kwargs)
                first = next(rows)
                if nested == 'walk':
                    assert [item.id for item in Other().iter_items(category='1_0')] == [50]
                elif nested == 'other-client':
                    assert next(Other().iter_items_by_page(*args, **kwargs)).id == 50
                else:
                    assert next(super().iter_items_by_page(category='1_0')).id == 50
                yield first
                yield from rows

        local_server.script(_page([41], _navigation(1, _NEXT)), _page([50], _navigation(1)),
                            _page([42], _navigation(2)), _page([50], _navigation(1)), Reply(404))
        assert [row.id for row in Client().iter_items(category='1_4')] == [41, 42]
        assert len(local_server.requests) == 4

    def test_late_parse_failure_on_last_page(self, local_server, client):
        local_server.script(_page([42, 'invalid'], _navigation(1)))
        items = client.iter_items(category='1_4')
        assert next(items).id == 42
        with pytest.raises(NyaaParseError) as caught:
            next(items)
        assert caught.value.page == 1
        assert len(local_server.requests) == 1
