from types import SimpleNamespace

import pytest
import requests

from pynyaasi.nyaasi import NyaaSiClient


def _item(id_):
    return SimpleNamespace(id=id_)


def _http_error(status):
    return requests.HTTPError(f'{status}', response=SimpleNamespace(status_code=status))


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

    def test_ends_on_403_after_the_first_page(self):
        client = _PagedClient([[1], _http_error(403)])
        assert [i.id for i in client.iter_items()] == [1]

    def test_403_on_the_first_page_is_an_error(self):
        client = _PagedClient([_http_error(403)])
        with pytest.raises(requests.HTTPError):
            list(client.iter_items())

    def test_403_on_the_page_asked_for_is_an_error(self):
        client = _PagedClient([[1], [2], _http_error(403)])
        with pytest.raises(requests.HTTPError):
            list(client.iter_items(from_page=3))

    @pytest.mark.parametrize('status', [404, 429, 500])
    def test_other_errors_are_raised(self, status):
        client = _PagedClient([[1], _http_error(status)])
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
