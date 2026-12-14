"""Exercise the sites' category boundaries with their real rows, navigation and out-of-range responses."""
from contextlib import contextmanager
from dataclasses import replace
from itertools import islice
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from pyquery import PyQuery as pq

from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import create_session
from test.testings.local_server import Reply

pytestmark = pytest.mark.filterwarnings('error::pynyaasi.client.NyaaFormatWarning')

# Each tuple names a category, filter and the last page at recording time.
# Include one-page listings, a one-row tail and a natural end just before the browse limit.
_NYAA_ENDINGS = [
    ('1_1', '0', 45), ('1_1', '1', 39), ('1_1', '2', 10),
    ('3_1', '2', 82), ('3_2', '2', 19),
    ('4_1', '2', 82), ('4_2', '2', 50), ('4_3', '2', 1), ('4_4', '2', 92),
    ('5_0', '2', 58), ('5_1', '0', 90), ('5_1', '1', 88), ('5_1', '2', 53),
    ('5_2', '0', 16), ('5_2', '1', 14), ('5_2', '2', 5),
    ('6_0', '0', 99), ('6_0', '1', 95), ('6_0', '2', 9),
    ('6_1', '0', 9), ('6_1', '1', 9), ('6_1', '2', 1),
    ('6_2', '0', 90), ('6_2', '1', 86), ('6_2', '2', 9),
]
_ENDINGS = [(NyaaSiClient, *ending) for ending in _NYAA_ENDINGS] + [(SukebeiClient, '2_1', '2', 21)]
_TRUSTED = [(NyaaSiClient, '6_1', 1), (SukebeiClient, '2_1', 21)]


def _page(response):
    return int(parse_qs(urlsplit(response.url).query)['p'][0])


def _ids(document):
    links = document('table.torrent-list tbody a[href^="/view/"]:not(.comments)')
    return [int(link.attr('href').split('/')[-1]) for link in links.items()]


def _statistics(document):
    """Use the site's tooltips and sort links as an independent check of the current layout."""
    table = document('table.torrent-list')
    headers = list(table('thead tr th'))
    positions = []
    for title, key in [('Seeders', 'seeders'), ('Leechers', 'leechers'), ('Completed downloads', 'downloads')]:
        cell, = table(f'thead th[title="{title}"]')
        href, = cell.xpath('./a/@href')
        assert parse_qs(urlsplit(href).query)['s'] == [key]
        positions.append(headers.index(cell))

    counts = []
    for row in table('tbody tr'):
        cells = [cell for cell in row.xpath('./td') for _ in range(int(cell.get('colspan', '1')))]
        assert len(cells) == len(headers)
        counts.append(tuple(int(''.join(cells[i].itertext())) for i in positions))
    return counts


@contextmanager
def _traced_client(client_class):
    class Retitled(client_class):
        def iter_items_by_page(self, *args, **kwargs):
            for row in super().iter_items_by_page(*args, **kwargs):
                yield replace(row, title=row.title.upper())

    responses = []

    def record(response, **kwargs):
        responses.append(response)

    with create_session() as session:
        session.hooks['response'].append(record)
        yield Retitled(session=session), responses


def _check_walk(client_class, start, last, **options):
    with _traced_client(client_class) as (client, responses):
        items = list(client.iter_items(from_page=start, **options))
        pages = [_page(response) for response in responses]
        if last == 100:
            assert pages == list(range(start, 102))
            assert responses[-1].status_code == 403
            listings = responses[:-1]
        else:
            assert pages == list(range(start, last + 1))
            listings = responses

        # Check against the actual responses so that changing counters and ordering are harmless.
        expected = {}
        for response in listings:
            assert response.status_code == 200
            document = pq(response.text)
            page_ids = _ids(document)
            assert page_ids
            counts = _statistics(document)
            assert len(counts) == len(page_ids)
            for resource_id, values in zip(page_ids, counts):
                expected.setdefault(resource_id, values)
            assert bool(document('nav a[rel="next"]')) == (response is not listings[-1])
        assert [item.id for item in items] == list(expected)
        assert [(item.seeders, item.leechers, item.downloads) for item in items] == list(expected.values())

        # Only an explicit request should reach the site's missing page. Record the 404 too.
        if last < 100:
            with pytest.raises(requests.HTTPError) as caught:
                list(client.iter_items_by_page(page=last + 1, **options))
            assert caught.value.response.status_code == 404
            assert [_page(response) for response in responses] == pages + [last + 1]


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,category,quality,last', _ENDINGS)
def test_category_tail(client_class, category, quality, last, category_last_page):
    last = category_last_page(client_class, category, quality, last)
    _check_walk(client_class, max(1, last - 1), last, category=category, filter=quality)


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,category,quality,last', [case for case in _ENDINGS if case[-1] > 1])
def test_start_at_last_page(client_class, category, quality, last, category_last_page):
    last = category_last_page(client_class, category, quality, last)
    _check_walk(client_class, last, last, category=category, filter=quality)


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,category,last', _TRUSTED)
@pytest.mark.parametrize('sort_by', ['comments', 'size', 'id', 'seeders', 'leechers', 'downloads'])
@pytest.mark.parametrize('order', ['asc', 'desc'])
def test_sorted_tail(client_class, category, last, sort_by, order, category_last_page):
    last = category_last_page(client_class, category, '2', last)
    _check_walk(client_class, last, last, category=category, filter='2', sort_by=sort_by, order=order)


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,category,last', _TRUSTED)
def test_omitted_query(client_class, category, last, category_last_page):
    last = category_last_page(client_class, category, '2', last)
    _check_walk(client_class, max(1, last - 1), last, query=None, category=category, filter='2')


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,category,last', [(NyaaSiClient, '5_2', 5), (SukebeiClient, '2_1', 21)])
def test_entire_category(client_class, category, last, category_last_page):
    last = category_last_page(client_class, category, '2', last)
    _check_walk(client_class, 1, last, category=category, filter='2')


@pytest.mark.unittest
@pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
@pytest.mark.parametrize('category,quality', [('0_0', '0'), ('1_2', '0'), ('1_2', '1'), ('1_2', '2')])
def test_browse_limit(client_class, category, quality):
    _check_walk(client_class, 99, 100, category=category, filter=quality)


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,category,quality,query,start', [
    pytest.param(NyaaSiClient, '0_0', '0', 'a', 13, id='nyaa-keyword'),
    pytest.param(SukebeiClient, '0_0', '0', 'a', 13, id='sukebei-keyword'),
    pytest.param(NyaaSiClient, '6_1', '2', '  ', 1, id='nyaa-spaces'),
    pytest.param(SukebeiClient, '2_1', '2', '  ', 21, id='sukebei-spaces'),
])
def test_keyword_continuation(client_class, category, quality, query, start):
    with _traced_client(client_class) as (client, responses):
        items = list(client.iter_items(query, category=category, filter=quality, from_page=start))
    assert len(responses) > 1
    ids = []
    for page, response in enumerate(responses, start):
        assert (_page(response), response.status_code) == (page, 200)
        assert parse_qs(urlsplit(response.url).query)['q'] == [query]
        ids.extend(_ids(pq(response.text)))
    assert [item.id for item in items] == list(dict.fromkeys(ids))


@pytest.mark.unittest
def test_retry_before_first_listing(local_server):
    # Only the successful page comes from the site. A transient gateway failure is scripted.
    with _traced_client(NyaaSiClient) as (client, responses):
        page = list(client.iter_items_by_page())
    assert len(responses) == 1
    assert len(page) == 75

    class Client(NyaaSiClient):
        __endpoint__ = local_server.url

    with create_session(retries=0) as session:
        local_server.script(Reply(502), Reply(body=responses[0].text))
        with pytest.raises(requests.HTTPError) as caught:
            next(Client(session=session).iter_items())
        assert caught.value.response.status_code == 502
        assert len(local_server.requests) == 1
    local_server.script(Reply(502), Reply(body=responses[0].text))
    assert [item.id for item in islice(Client().iter_items(), 75)] == [item.id for item in page]
    assert len(local_server.requests) == 2
