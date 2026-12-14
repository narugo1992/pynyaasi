"""Replay detail pages over loopback with one change to the recorded markup at a time."""
import warnings
from copy import deepcopy
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
from lxml import html
from vcr.cassette import Cassette

from pynyaasi.client import Directory, File, NyaaFormatWarning, NyaaParseError
from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import create_session
from test.testings.cassette import cassette_path
from test.testings.local_server import Reply


class _Detail:
    """Send the same response through a direct request and a verified hash redirect."""

    def __init__(self, client, server, site):
        self.client = client
        self.server = server
        name = ('test/client/test_search_responses.py::TestHashSearch::'
                f'test_hash_redirect_yields_one_item[iter_items-hex-{site}]')
        tape = Cassette.load(path=cassette_path(name))
        self.query = parse_qs(urlsplit(tape.requests[0].uri).query)['q'][0]
        self.path = urlsplit(tape.requests[1].uri).path
        self.id = int(self.path.split('/')[-1])
        self.document = html.fromstring(tape.responses[1]['body']['string'].decode('utf-8'))
        self.metadata, self.description, self.files, self.comments = self.document.cssselect('body > .container > .panel')

    def reply(self):
        return Reply(body=html.tostring(self.document, encoding='unicode'))

    def get(self):
        self.server.script(self.reply(), Reply(403))
        item = self.client.get_resource(self.id)
        assert self.server.requests == [self.path]
        return item

    def search(self, **kwargs):
        self.server.script(Reply(302, headers={'Location': self.path}), self.reply(), Reply(403))
        hits = list(self.client.iter_items(self.query, **kwargs))
        assert [urlsplit(path).path for path in self.server.requests] == ['/', self.path]
        return hits

    def reject(self):
        with warnings.catch_warnings():
            warnings.simplefilter('error', NyaaFormatWarning)
            with pytest.raises(NyaaParseError) as direct:
                self.get()
            assert self.server.requests == [self.path]
            with pytest.raises(NyaaParseError) as search:
                self.search()
            assert len(self.server.requests) == 2
        for exc, operation, page in [(direct.value, 'get_resource', None), (search.value, 'search', 1)]:
            assert (exc.site, exc.operation, exc.page, exc.resource_id) == (self.server.url, operation, page, self.id)
            assert self.query not in str(exc)


@pytest.fixture(params=[(NyaaSiClient, 'nyaa'), (SukebeiClient, 'sukebei')], ids=['nyaa', 'sukebei'])
def detail(request, local_server):
    client_class, site = request.param

    class Client(client_class):
        __endpoint__ = local_server.url

    with create_session(retries=0) as session:
        session.trust_env = False
        yield _Detail(Client(session=session), local_server, site)


_NOTICE = """<div class="panel panel-danger">
<div class="panel-heading"><h3 class="panel-title">Notice</h3></div>
<div class="panel-body"><ul><li><i class="fa-file"></i>decoy<span class="file-size">(1 Byte)</span></li></ul></div>
<div class="panel-footer"><a href="/help">Help</a></div></div>"""


@pytest.mark.unittest
class TestDetailPanels:
    def test_notice_before_file_list_preserves_tree(self, detail):
        folder = detail.files.cssselect('a.folder > i')[0]
        folder.tail = 'Folder  A'
        detail.files.cssselect('i.fa-file')[0].tail = 'Some  file'
        original = detail.get()
        assert isinstance(original.directory_tree, Directory)
        assert original.directory_tree.name == 'Folder  A'
        assert original.directory_tree[0].name == 'Some  file'
        detail.files.addprevious(html.fromstring(_NOTICE))
        assert detail.get() == original

    @pytest.mark.parametrize('position', ['first', 'middle', 'last', 'reverse'])
    def test_detail_and_hash_ignore_unrelated_panels(self, detail, position):
        original = detail.get()
        hit, = detail.search()
        assert hit.id == original.id == detail.id
        notice = html.fromstring(_NOTICE)
        if position == 'first':
            detail.metadata.addprevious(notice)
        elif position == 'middle':
            detail.description.addprevious(notice)
        elif position == 'last':
            detail.comments.addnext(notice)
        else:
            detail.metadata.addprevious(detail.comments)
            detail.description.addnext(detail.metadata)
            detail.description.addprevious(detail.files)
        assert detail.get() == original
        assert detail.search() == [hit]

    def test_single_file_and_no_description_panel(self, detail):
        root, = detail.files.cssselect('.torrent-file-list > ul')
        leaf = root.cssselect('li > i.fa-file')[0].getparent()
        root[:] = [leaf]
        leaf[0].tail = 'Single  file'
        original = detail.get()
        assert isinstance(original.directory_tree, File)
        assert original.directory_tree.name == 'Single  file'
        detail.files.addprevious(html.fromstring(_NOTICE))
        assert detail.get() == original
        detail.description.drop_tree()
        detail.comments.addnext(html.fromstring(_NOTICE))
        expected = replace(original, description_md=None)
        assert detail.get() == expected

    @pytest.mark.parametrize('field', ['metadata', 'description', 'files'])
    def test_competing_panels(self, detail, field):
        panel = getattr(detail, field)
        duplicate = deepcopy(panel)
        duplicate.set('class', 'panel panel-danger')
        panel.addnext(duplicate)
        detail.reject()

    @pytest.mark.parametrize('field', ['metadata', 'files'])
    def test_missing_panel(self, detail, field):
        panel = getattr(detail, field)
        panel.addnext(html.fromstring(_NOTICE))
        panel.drop_tree()
        detail.reject()

    @pytest.mark.parametrize('selector', ['.panel-heading', '.panel-title', '.panel-body'])
    def test_ambiguous_metadata(self, detail, selector):
        element, = detail.metadata.cssselect(selector)
        duplicate = deepcopy(element)
        duplicate.text = 'Contradiction'
        element.addnext(duplicate)
        detail.reject()
