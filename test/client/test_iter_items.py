from types import SimpleNamespace

import pytest
import requests

from pynyaasi.nyaasi import NyaaSiClient

_PAGE_LIMIT = "You've exceeded the maximum number of pages. Please make your search query less broad."


def _item(id_):
    return SimpleNamespace(id=id_)


def _http_error(status, text=''):
    return requests.HTTPError(f'{status}', response=SimpleNamespace(status_code=status, text=text))


class _PagedClient(NyaaSiClient):
    """A client whose pages are given, so that edge cases of the site can be played without a network."""

    def __init__(self, pages):
        super().__init__(session=object())
        self._pages = pages
        self.requested = []
        self.consumed = 0

    def iter_items_by_page(self, query='', filter=..., category=..., sort_by=None, order=None, page=1):
        # a generator like the real one: the request, and so a refusal of the site, happens on the first next()
        self.requested.append(page)
        value = self._pages[page - 1]
        if isinstance(value, Exception):
            raise value
        for i in value:
            self.consumed += 1
            yield _item(i)


@pytest.mark.unittest
class TestIterItems:
    def test_ends_on_an_empty_page(self):
        client = _PagedClient([[1, 2], [3], []])
        assert [i.id for i in client.iter_items()] == [1, 2, 3]
        assert client.requested == [1, 2, 3]

    def test_ends_when_a_page_repeats(self):
        client = _PagedClient([[1, 2], [3], [3], [3]])
        assert [i.id for i in client.iter_items()] == [1, 2, 3]
        assert client.requested == [1, 2, 3]

    def test_every_item_once_when_pages_drift(self):
        # a new upload pushes 2 to the next page while we crawl
        client = _PagedClient([[1, 2], [2, 3], [3], [3]])
        assert [i.id for i in client.iter_items()] == [1, 2, 3]

    @pytest.mark.parametrize('query, start', [('fire force', 1), ('', 1), ('', 100)])
    @pytest.mark.parametrize('body', [
        pytest.param('Forbidden', id='ordinary'),
        pytest.param('', id='empty'),
        pytest.param("You've exceeded the maximum number of pages.", id='partial'),
        pytest.param('<html>' + _PAGE_LIMIT + '</html>', id='embedded'),
    ])
    def test_unrelated_403_propagates(self, query, start, body):
        refusal = _http_error(403, body)
        client = _PagedClient([[]] * (start - 1) + [[42], refusal])
        items = client.iter_items(query, from_page=start)
        assert next(items).id == 42
        with pytest.raises(requests.HTTPError) as caught:
            next(items)
        assert caught.value is refusal
        assert caught.value.response is refusal.response
        assert client.requested == [start, start + 1]

    def test_ends_at_the_page_limit(self):
        limit = _http_error(403, '\n' + _PAGE_LIMIT.replace('Please make', 'Please\n  make') + '\n')
        client = _PagedClient([[1], limit])
        assert [i.id for i in client.iter_items()] == [1]
        assert client.requested == [1, 2]

    @pytest.mark.parametrize('last_start, expected_count', [(76, 150), (75, 149)])
    def test_last_pages_may_overlap(self, last_start, expected_count):
        # One new upload between requests can push the last item of page 99 onto page 100.
        client = _PagedClient([[]] * 98 + [
            range(1, 76), range(last_start, last_start + 75), _http_error(403, _PAGE_LIMIT),
        ])
        assert [item.id for item in client.iter_items(from_page=99)] == list(range(1, expected_count + 1))
        assert client.requested == [99, 100, 101]

    def test_refusal_after_the_first_row_is_raised(self):
        refusal = _http_error(403, _PAGE_LIMIT)

        def interrupted_page():
            yield 2
            raise refusal

        items = _PagedClient([[1], interrupted_page()]).iter_items()
        assert [next(items).id, next(items).id] == [1, 2]
        with pytest.raises(requests.HTTPError) as caught:
            next(items)
        assert caught.value is refusal

    def test_403_on_the_first_page_is_an_error(self):
        client = _PagedClient([_http_error(403)])
        with pytest.raises(requests.HTTPError):
            list(client.iter_items())

    def test_403_on_the_page_asked_for_is_an_error(self):
        client = _PagedClient([[1], [2], _http_error(403, _PAGE_LIMIT)])
        with pytest.raises(requests.HTTPError):
            list(client.iter_items(from_page=3))

    @pytest.mark.parametrize('status', [404, 429, 500])
    def test_other_errors_are_raised(self, status):
        client = _PagedClient([[1], _http_error(status, _PAGE_LIMIT)])
        with pytest.raises(requests.HTTPError):
            list(client.iter_items())

    def test_error_without_response_is_raised(self):
        client = _PagedClient([[1], requests.HTTPError('boom')])
        with pytest.raises(requests.HTTPError):
            list(client.iter_items())

    def test_is_lazy(self):
        """Nothing is read ahead: neither the rest of a page nor the next page before they are asked for."""
        client = _PagedClient([[1, 2, 3], [4]])
        iterator = client.iter_items()
        assert client.requested == []

        assert next(iterator).id == 1
        assert client.requested == [1]
        assert client.consumed == 1

        assert [next(iterator).id for _ in range(3)] == [2, 3, 4]
        assert client.requested == [1, 2]
