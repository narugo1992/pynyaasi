from functools import lru_cache

import pytest
from pyquery import PyQuery as pq

from pynyaasi.utils import create_session


@pytest.fixture(scope='session')
def category_last_page(nyaa_record_mode):
    """Keep replay deterministic and locate the visible end again on a live catalogue."""
    @lru_cache(maxsize=None)
    def locate(client_class, category, quality, recorded):
        if nyaa_record_mode != 'live':
            return recorded

        # Start just before the recorded tail. A single deletion can remove a one-row last page.
        # The sites show only a window of links, so follow its right edge if the category has grown.
        page = max(1, recorded - 2)
        documents = []

        def capture(response, **kwargs):
            documents.append(pq(response.text))

        with create_session() as session:
            session.hooks['response'].append(capture)
            client = client_class(session=session)
            while True:
                list(client.iter_items_by_page(category=category, filter=quality, page=page))
                pager = documents[-1]('ul.pagination')
                assert len(pager) == 1
                if not pager('a[rel="next"]'):
                    return page
                last = max(int(a.text) for a in pager('a') if a.text.strip().isdigit())
                assert page < last <= 100
                page = last

    return locate
