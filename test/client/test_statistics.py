"""Exercise changes to recorded statistics over loopback, including in live runs."""
import warnings
from copy import deepcopy
from dataclasses import replace
from itertools import permutations
from typing import Optional, get_type_hints
from urllib.parse import parse_qs, urlsplit

import pytest
from lxml import html
from vcr.cassette import Cassette

from pynyaasi.client import ListItem, NyaaFormatWarning, NyaaParseError, ResourceItem
from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import create_session
from test.testings.cassette import cassette_path
from test.testings.local_server import Reply


def _document(recording, name):
    response, = Cassette.load(path=cassette_path(f'{recording}::{name}')).responses
    return html.fromstring(response['body']['string'].decode('utf-8'))


def _reply(document):
    return Reply(body=html.tostring(document, encoding='unicode'))


@pytest.mark.unittest
def test_optional_counter_types():
    for cls in (ListItem, ResourceItem):
        types = get_type_hints(cls)
        assert types['seeders'] == types['leechers'] == types['downloads'] == Optional[int]
        assert types['timestamp'] is int
    assert get_type_hints(ListItem)['comments'] == Optional[int]


@pytest.mark.unittest
@pytest.mark.parametrize('client_class', [NyaaSiClient, SukebeiClient])
class TestRecordedStatistics:
    @pytest.fixture
    def recording(self, client_class):
        return {
            NyaaSiClient: 'test/nyaasi/test_client.py::TestNyaasiClient',
            SukebeiClient: 'test/sukebei/test_client.py::TestSukebeiClient',
        }[client_class]

    @pytest.fixture
    def client(self, local_server, client_class):
        class Client(client_class):
            __endpoint__ = local_server.url

        with create_session(retries=0) as session:
            session.trust_env = False
            yield Client(session=session)

    @pytest.fixture
    def listing(self, recording):
        return _document(recording, 'test_iter_items_by_page')

    @pytest.mark.parametrize('insert', [True, False])
    def test_columns_follow_headers(self, client, local_server, listing, insert):
        local_server.script(_reply(listing))
        expected = list(client.iter_items_by_page())
        assert len({item.id for item in expected}) == len(expected) == 75
        header, = listing.xpath('//table/thead/tr')
        rows = listing.xpath('//table/tbody/tr')
        # The title spans Name and Comments, so the first counter has a different
        # physical index in the header and in a body row.
        if insert:
            header.insert(6, html.fromstring('<th class="hdr-views">Views</th>'))
            for row in rows:
                row.insert(5, html.fromstring('<td>99999</td>'))
        original = [(row, row[-3:]) for row in [header, *rows]]
        for order in permutations(range(3)):
            for row, columns in original:
                for index in order:
                    row.append(columns[index])
            local_server.script(_reply(listing))
            actual = list(client.iter_items_by_page())
            assert len(local_server.requests) == 1
            assert [item.id for item in actual] == [item.id for item in expected]
            assert actual == expected

    @pytest.mark.parametrize('selector, attribute, value', [
        ('th[4]', 'class', 'hdr-extra'),
        ('th[7]', 'class', 'hdr-downloads'),
        ('th[7]', 'class', 'sorting text-center'),
        ('th[7]', 'class', 'hdr-seeders hdr-views'),
        ('th[7]', 'class', 'hdr-views'),
        ('th[7]', 'title', 'Leechers'),
        ('th[7]', 'title', 'Views'),
        ('th[7]', 'aria-label', 'Downloads'),
        ('th[7]/a', 'title', 'Leechers'),
        ('th[7]/a', 'aria-label', 'Downloads'),
        ('th[7]/i', 'class', 'fa fa-arrow-down'),
        ('th[7]/a', 'href', '/?s=seeders&s=leechers'),
        ('th[6]', 'colspan', '2'),
        ('th[7]', 'rowspan', '2'),
        ('th[3]', 'class', 'hdr-views'),
    ])
    def test_ambiguous_header(self, client, local_server, listing, selector, attribute, value):
        head, = listing.xpath('//table/thead/tr/' + selector)
        head.set(attribute, value)
        local_server.script(_reply(listing))
        with pytest.raises(NyaaParseError) as caught:
            next(client.iter_items_by_page(page=7))
        error = caught.value
        assert (error.site, error.operation, error.page) == (local_server.url, 'search', 7)
        assert len(local_server.requests) == 1

    def test_multiple_header_rows(self, client, local_server, listing):
        head, = listing.xpath('//table/thead')
        head.append(html.fromstring('<tr><th>Views</th></tr>'))
        local_server.script(_reply(listing))
        with pytest.raises(NyaaParseError) as caught:
            next(client.iter_items_by_page())
        assert caught.value.page == 1

    def test_conflicting_visible_label(self, client, local_server, listing):
        column, = listing.xpath('//table/thead/tr/th[7]')
        column.text = 'Leechers'
        local_server.script(_reply(listing))
        with pytest.raises(NyaaParseError):
            next(client.iter_items_by_page())

    @pytest.mark.parametrize('href', ['/view/42#comments', 'https://[/view/42'])
    def test_invalid_title_link(self, client, local_server, listing, href):
        title, = listing.xpath('//table/tbody/tr[1]/td[2]')
        title[:] = [html.fromstring(f'<a href="{href}" title="Comments">4</a>')]
        local_server.script(_reply(listing))
        with pytest.raises(NyaaParseError) as caught:
            next(client.iter_items_by_page())
        assert caught.value.page == 1

    @pytest.mark.parametrize('damage', ['short', 'extra', 'title', 'colspan', 'rowspan', 'unpaired', 'text'])
    def test_damaged_later_page(self, client, local_server, listing, damage):
        first = _reply(listing)
        row, = listing.xpath('//table/tbody/tr[1]')
        row[1][-1].set('href', '/view/42')
        if damage == 'short':
            row.remove(row[-1])
        elif damage == 'extra':
            row.insert(5, html.fromstring('<td>99999</td>'))
        elif damage == 'title':
            row[1].set('colspan', '3')
        elif damage == 'colspan':
            row[-1].set('colspan', '0')
        elif damage == 'rowspan':
            row[-1].set('rowspan', '2')
        elif damage == 'unpaired':
            header, = listing.xpath('//table/thead/tr')
            header.remove(header[-1])
        else:
            row[-1].tail = '99999'
        local_server.script(first, _reply(listing), Reply(403))
        items = client.iter_items()
        assert not local_server.requests
        for _ in range(75):
            next(items)
        assert len(local_server.requests) == 1
        with pytest.raises(NyaaParseError) as caught:
            next(items)
        error = caught.value
        assert (error.site, error.operation, error.page) == (local_server.url, 'search', 2)
        assert len(local_server.requests) == 2

    @pytest.mark.parametrize('method', ['iter_items_by_page', 'iter_items'])
    def test_zero_and_placeholders(self, client, local_server, listing, method):
        local_server.script(_reply(listing))
        expected = list(client.iter_items_by_page())
        rows = listing.xpath('//table/tbody/tr')
        rows[0][5].text = '0'
        rows[1][6].text = '-'
        # The number and location of comment links can change on a fresh recording.
        link = html.fromstring('<a class="comments"><i class="fa fa-comments-o"></i>-</a>')
        link.set('href', f'/view/{expected[0].id}#comments')
        rows[0][1][:] = [link, rows[0][1][-1]]
        rows[1][1][:] = [rows[1][1][-1]]
        expected[0] = replace(expected[0], seeders=0, comments=None)
        expected[1] = replace(expected[1], leechers=None, comments=0)
        local_server.script(_reply(listing), Reply(body='<div class="container"><h3>No results found</h3></div>'))
        items = getattr(client, method)('private query', sort_by='seeders', order='asc')
        assert not local_server.requests
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            assert list(items) == expected
        assert len(local_server.requests) == (1 if method == 'iter_items_by_page' else 2)
        query = parse_qs(urlsplit(local_server.requests[0]).query)
        assert (query['s'], query['o']) == (['seeders'], ['asc'])
        self._check_warnings(seen, local_server, 1, [(expected[0].id, 'comments'), (expected[1].id, 'leechers')])

    @staticmethod
    def _check_warnings(seen, server, page, affected):
        for warning in seen:
            assert warning.category is NyaaFormatWarning
            detail = warning.message
            assert detail.site == server.url and detail.page == page
            assert detail.operation == ('get_resource' if page is None else 'search')
            assert detail.reason and 'private query' not in str(detail)
        assert sorted((w.message.resource_id, w.message.field) for w in seen) == sorted(affected)

    @pytest.mark.parametrize('fields', [('leechers',), ('seeders', 'leechers', 'downloads')])
    def test_disabled_columns(self, client, local_server, listing, fields):
        local_server.script(_reply(listing))
        expected = list(client.iter_items_by_page())
        header, = listing.xpath('//table/thead/tr')
        for field in fields:
            column, = header.xpath(f'th[contains(@class,"hdr-{field}")]')
            index = header.index(column) - 1
            header.remove(column)
            for row in listing.xpath('//table/tbody/tr'):
                row.remove(row[index])
        local_server.script(_reply(listing))
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            items = list(client.iter_items_by_page(page=7))
        assert items == [replace(item, **dict.fromkeys(fields)) for item in expected]
        self._check_warnings(seen, local_server, 7, [(item.id, field) for item in items for field in fields])
        assert len(local_server.requests) == 1

        local_server.script(_reply(listing))
        with warnings.catch_warnings():
            warnings.simplefilter('error', NyaaFormatWarning)
            with pytest.raises(NyaaFormatWarning) as caught:
                next(client.iter_items())
        assert caught.value.resource_id == expected[0].id
        assert len(local_server.requests) == 1

    @pytest.mark.parametrize('value', ['?', '-1', '', '1_000'])
    def test_malformed_count(self, client, local_server, listing, value):
        row, = listing.xpath('//table/tbody/tr[1]')
        row[6].text = value
        local_server.script(_reply(listing))
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            with pytest.raises(NyaaParseError) as caught:
                next(client.iter_items_by_page())
        assert caught.value.resource_id == int(row[1][-1].get('href').split('/')[-1])
        assert len(local_server.requests) == 1

    def test_markup_around_one_number(self, client, local_server, listing):
        cell, = listing.xpath('//table/tbody/tr[1]/td[6]')
        cell.text = ''
        cell.extend(html.fragments_fromstring('<!--old value 99--><span>42</span>'))
        local_server.script(_reply(listing))
        assert next(client.iter_items_by_page()).seeders == 42

    def test_placeholder_does_not_mask_invalid_date(self, client, local_server, listing):
        row, = listing.xpath('//table/tbody/tr[1]')
        row[4].set('data-timestamp', '-')
        row[5].text = 'Coming soon'
        local_server.script(_reply(listing))
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            with pytest.raises(NyaaParseError) as caught:
                next(client.iter_items_by_page())
        assert caught.value.resource_id == int(row[1][-1].get('href').split('/')[-1])

    @pytest.mark.parametrize('damage', ['numbers', 'comments', 'duplicate', 'renamed', 'target', 'text'])
    def test_ambiguous_counts(self, client, local_server, listing, damage):
        row, = listing.xpath('//table/tbody/tr[1]')
        title = row[1][-1]
        link = html.fromstring('<a class="comments">4</a>')
        link.set('href', title.get('href') + '#comments')
        row[1][:] = [link, title]
        if damage in ('numbers', 'comments'):
            cell = row[5] if damage == 'numbers' else link
            cell.text = ''
            cell.extend(html.fragments_fromstring('<span>42</span><span>16</span>'))
        elif damage == 'duplicate':
            link.addnext(deepcopy(link))
        elif damage == 'renamed':
            link.set('class', 'changed')
        elif damage == 'target':
            link.set('href', '/view/42#comments')
        else:
            row[1].remove(link)
            row[1].text = '4'
        local_server.script(_reply(listing))
        with pytest.raises(NyaaParseError) as caught:
            next(client.iter_items_by_page())
        assert caught.value.resource_id == int(row[1][-1].get('href').split('/')[-1])

    @pytest.mark.parametrize('markup', [
        '<span><script>99</script></span>', '<template>23</template>', '<span hidden>42</span>',
        '<span style="display: none">15</span>', '<noscript>17</noscript>',
        '<span class="hidden">19</span>', '<span style="visibility:hidden">14</span>',
    ])
    def test_hidden_counter(self, client, local_server, listing, markup):
        cell, = listing.xpath('//table/tbody/tr[1]/td[6]')
        cell.text = ''
        cell.append(html.fromstring(markup))
        local_server.script(_reply(listing))
        with pytest.raises(NyaaParseError):
            next(client.iter_items_by_page())

    @pytest.mark.parametrize('change', ['placeholder', 'omitted', 'duplicate', 'unpaired', 'invalid'])
    def test_resource_counters(self, client, local_server, client_class, recording, change):
        resource_id = {NyaaSiClient: 1174590, SukebeiClient: 3981804}[client_class]
        document = _document(recording, 'test_get_resource_1')
        local_server.script(_reply(document))
        expected = client.get_resource(resource_id)
        label, = document.xpath('//div[text()="Seeders:"]')
        value = label.getnext()
        if change == 'placeholder':
            value[0].text = 'Coming soon'
        elif change == 'omitted':
            row = label.getparent()
            row.remove(label)
            row.remove(value)
        elif change == 'duplicate':
            row = label.getparent()
            row.append(html.fromstring('<div class="col-md-1">Seeders:</div>'))
            row.append(html.fromstring('<div class="col-md-5">99999</div>'))
        elif change == 'unpaired':
            label.getparent().remove(value)
        else:
            value[0].text = '-1'
        local_server.script(_reply(document))
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            if change in ('placeholder', 'omitted'):
                assert client.get_resource(resource_id) == replace(expected, seeders=None)
                self._check_warnings(seen, local_server, None, [(resource_id, 'seeders')])
            else:
                with pytest.raises(NyaaParseError) as caught:
                    client.get_resource(resource_id)
                assert caught.value.resource_id == resource_id
                assert not seen
        assert local_server.requests == [f'/view/{resource_id}']

    @pytest.fixture
    def hash_page(self, client_class):
        site = {NyaaSiClient: 'nyaa', SukebeiClient: 'sukebei'}[client_class]
        name = ('test/client/test_search_responses.py::TestHashSearch::'
                f'test_hash_redirect_yields_one_item[iter_items-hex-{site}]')
        tape = Cassette.load(path=cassette_path(name))
        query = parse_qs(urlsplit(tape.requests[0].uri).query)['q'][0]
        target = urlsplit(tape.requests[1].uri).path
        document = html.fromstring(tape.responses[1]['body']['string'].decode('utf-8'))
        return query, target, document

    @pytest.mark.parametrize('change', ['downloads', 'timestamp', 'before', 'after', 'split', 'mispaired',
                                        'renamed', 'text', 'orphan', 'extra'])
    def test_ambiguous_resource_fields(self, client, local_server, hash_page, change):
        query, target, document = hash_page
        resource_id = int(target.split('/')[-1])
        label, = document.xpath('//div[text()="Completed:"]')
        row = label.getparent()
        value = label.getnext()
        if change in ('downloads', 'timestamp'):
            if change == 'timestamp':
                label, = document.xpath('//div[text()="Date:"]')
            label.text = change.title() + ':'
            label.getnext().text = '?'
        elif change in ('before', 'after'):
            index = 0 if change == 'before' else len(row)
            row.insert(index, html.fromstring('<div class="col-md-1">Downloads:</div>'))
            row.insert(index + 1, html.fromstring('<div class="col-md-5">Coming soon</div>'))
        elif change == 'split':
            value.text = ''
            value.extend(html.fragments_fromstring('<span>42</span><span>16</span>'))
        elif change == 'renamed':
            label.set('class', 'changed-label')
            value.set('class', 'changed-value')
        elif change == 'text':
            label.tail = '42'
        elif change in ('orphan', 'extra'):
            if change == 'extra':
                label, value = deepcopy(label), deepcopy(value)
                value.text = '99999'
            row.addnext(value)
            row.addnext(label)
        else:
            row.insert(1, label)

        local_server.script(_reply(document))
        with pytest.raises(NyaaParseError) as direct:
            client.get_resource(resource_id)
        assert direct.value.resource_id == resource_id and direct.value.page is None
        assert local_server.requests == [target]
        local_server.script(Reply(302, headers={'Location': target}), _reply(document), Reply(403))
        with pytest.raises(NyaaParseError) as hit:
            next(client.iter_items(query))
        assert hit.value.resource_id == resource_id and hit.value.page == 1
        assert len(local_server.requests) == 2

    def test_duplicate_comment_headings(self, client, local_server, hash_page):
        query, target, document = hash_page
        comments, = document.xpath('//*[@id="comments"]//*[@class="panel-title"]')
        comments.addnext(html.fromstring('<h3 class="panel-title">Comments - 10</h3>'))
        local_server.script(Reply(302, headers={'Location': target}), _reply(document), Reply(403))
        with pytest.raises(NyaaParseError) as caught:
            next(client.iter_items(query))
        assert caught.value.resource_id == int(target.split('/')[-1])
        assert len(local_server.requests) == 2

    @pytest.mark.parametrize('method', ['iter_items', 'iter_items_by_page'])
    def test_hash_counters_after_filtering(self, client, local_server, hash_page, method):
        query, target, document = hash_page
        redirect = Reply(302, headers={'Location': target})
        local_server.script(redirect, _reply(document), Reply(403))
        search = getattr(client, method)
        expected, = search(query)
        seeders, = document.xpath('//div[text()="Seeders:"]')
        assert expected.seeders == int(seeders.getnext().text_content())
        label, = document.xpath('//div[text()="Completed:"]')
        label.getnext().text = 'Coming soon'
        comments, = document.xpath('//*[@id="comments"]//*[@class="panel-title"]')
        assert expected.comments == int(comments.text_content().split('-')[-1])
        comments.text = 'Comments - -'

        for category in ('2_0', '1_0'):
            local_server.script(redirect, _reply(document), Reply(403))
            items = search(query, category=category)
            assert not local_server.requests
            with warnings.catch_warnings(record=True) as seen:
                warnings.simplefilter('always')
                if category == '2_0':
                    assert list(items) == []
                    assert not seen
                else:
                    assert list(items) == [replace(expected, comments=None, downloads=None)]
                    self._check_warnings(seen, local_server, 1, [(expected.id, 'downloads'), (expected.id, 'comments')])
            request, detail = local_server.requests
            assert parse_qs(urlsplit(request).query)['c'] == [category]
            assert detail == target

        comments.text = 'Comments - ?'
        local_server.script(redirect, _reply(document), Reply(403))
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            with pytest.raises(NyaaParseError) as caught:
                next(search(query))
        assert caught.value.resource_id == expected.id
        assert len(local_server.requests) == 2
