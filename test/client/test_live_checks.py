"""Challenge the site checks using recorded responses and plausible but wrong public results."""
from base64 import b32encode
from dataclasses import replace

import pytest
from lxml import html
from vcr.cassette import Cassette

from pynyaasi.client import NyaaFormatWarning
from pynyaasi.nyaasi import CategoryType as NyaaCategory, NyaaSiClient
from pynyaasi.sukebei import CategoryType as SukebeiCategory, SukebeiClient
from pynyaasi.utils import create_session
from test.testings.cassette import cassette_path
from test.testings.checks import check_list, check_resource
from test.testings.local_server import Reply
from test.testings.observations import SiteMismatch, check_detail, check_listing, check_pair, check_search_limit

pytestmark = pytest.mark.unittest


@pytest.fixture(params=[
    pytest.param((NyaaSiClient, NyaaCategory, 'nyaasi/test_client.py::TestNyaasiClient', 1174590), id='nyaa'),
    pytest.param((SukebeiClient, SukebeiCategory, 'sukebei/test_client.py::TestSukebeiClient', 3981804), id='sukebei'),
])
def site(request, local_server):
    client_class, category, recording, resource_id = request.param

    class Client(client_class):
        __endpoint__ = local_server.url

    def page(name, index=0):
        path = cassette_path(f'test/{recording}::test_{name}')
        return _document(Cassette.load(path=path).responses[index])

    with create_session(retries=0) as session:
        session.trust_env = False
        responses = []
        session.hooks['response'].append(lambda response, **kwargs: responses.append(response))
        yield Client(session=session), category, resource_id, page, responses


def _document(record):
    return html.fromstring(record['body']['string'].decode('utf-8'))


def _reply(document):
    return Reply(body=html.tostring(document, encoding='unicode'))


def test_shifted_counts(site, local_server):
    client, category, _, page, responses = site
    listing = page('iter_items_by_page')
    header, = listing.xpath('//table/thead/tr')
    header.insert(6, html.fromstring('<th class="hdr-views">Views</th>'))
    for row in listing.xpath('//table/tbody/tr'):
        row.insert(5, html.fromstring('<td>99999</td>'))
    local_server.script(_reply(listing))
    rows = list(client.iter_items_by_page())
    assert len(rows) == 75
    check_list(rows, local_server.url, category, responses)
    # Simulate a consumer receiving the old positional assignment with every ID still correct.
    wrong = [replace(row, seeders=99999, leechers=row.seeders, downloads=row.leechers) for row in rows]
    with pytest.raises(SiteMismatch, match='seeders'):
        check_list(wrong, local_server.url, category, responses)


def test_lost_tree_with_plausible_reason(site, local_server):
    client, category, resource_id, page, responses = site
    detail = page('get_resource_1')
    detail.cssselect('.panel-body.torrent-file-list')[0].getparent().addprevious(
        html.fromstring('<div class="panel">Notice</div>'))
    local_server.script(_reply(detail))
    item = client.get_resource(resource_id)
    assert item.directory_tree is not None
    check_resource(item, local_server.url, category, responses)
    wrong = replace(item, directory_tree=None, file_list_unavailable_reason='unavailable')
    with pytest.raises(SiteMismatch, match='file list'):
        check_resource(wrong, local_server.url, category, responses)


def test_one_wrong_field_in_a_later_row(site, local_server):
    client, category, _, page, responses = site
    listing = page('iter_items_by_page')
    local_server.script(_reply(listing))
    rows = list(client.iter_items_by_page(page=7))
    first, last = rows[0], rows[-1]
    download = None if last.torrent_download_url else f'{local_server.url}/download/{last.id}.torrent'
    changes = dict(title='wrong title', comments=999999, size_raw='999999 TiB',
                   leechers=999999, downloads=999999, timestamp=last.timestamp - 1,
                   is_trusted=not last.is_trusted, is_remake=not last.is_remake, is_hidden=not last.is_hidden,
                   torrent_download_url=download, magnet_url=first.magnet_url)
    choices = [code for code in category if code != last.category and not code.value.endswith('_0')]
    changes['category'] = choices[0]
    check_list(rows, local_server.url, category, responses)
    for field, value in changes.items():
        assert getattr(last, field) != value
        wrong = replace(last, **{field: value})
        with pytest.raises(SiteMismatch, match=field):
            check_list([*rows[:-1], wrong], local_server.url, category, responses)
    with pytest.raises(SiteMismatch, match='order'):
        check_list(rows[::-1], local_server.url, category, responses)


def test_unrelated_footer_and_wrong_metadata(site, local_server):
    client, category, resource_id, page, responses = site
    detail = page('get_resource_1')
    detail.cssselect('.panel-footer')[0].append(html.fromstring('<a href="/help">Help</a>'))
    local_server.script(_reply(detail))
    item = client.get_resource(resource_id)
    check_resource(item, local_server.url, category, responses)
    for field, value in dict(title='wrong title', timestamp=item.timestamp - 1, seeders=999999,
                             submitter='wrong submitter', submitter_url=f'{local_server.url}/user/another',
                             is_trusted=not item.is_trusted, is_remake=not item.is_remake, is_hidden=not item.is_hidden,
                             leechers=999999, downloads=999999, information='wrong information',
                             description_md='wrong description', torrent_download_url=None).items():
        assert getattr(item, field) != value
        wrong = replace(item, **{field: value})
        with pytest.raises(SiteMismatch, match=field):
            check_resource(wrong, local_server.url, category, responses)


@pytest.mark.parametrize('label, name', [
    ('Anonymous', 'Anonymous'),
    ('Anonymous&#8239;(192.0.2.8)', 'Anonymous'),
    ('Unlinked name', 'Unlinked name'),
])
def test_unlinked_submitter(site, local_server, label, name):
    client, category, resource_id, page, responses = site
    detail = page('get_resource_1')
    submitter, = detail.xpath('//div[normalize-space(.)="Submitter:"]')
    cell = submitter.getnext()
    cell.text = None
    cell[:] = [html.fromstring(f'<span>{label}</span>')]
    local_server.script(_reply(detail))
    item = client.get_resource(resource_id)
    assert (item.submitter, item.submitter_url) == (name, None)
    check_resource(item, local_server.url, category, responses)
    with pytest.raises(SiteMismatch, match='submitter'):
        check_resource(replace(item, submitter='wrong'), local_server.url, category, responses)


def test_relative_download_in_detail_footer(site, local_server):
    client, category, resource_id, page, responses = site
    detail = page('get_resource_1')
    download, = detail.cssselect('.panel-footer a[href^="/download/"]')
    download.set('href', f'../download/{resource_id}.torrent')
    local_server.script(_reply(detail))
    item = client.get_resource(resource_id)
    assert item.torrent_download_url == f'{local_server.url}/download/{resource_id}.torrent'
    check_resource(item, local_server.url, category, responses)


@pytest.mark.parametrize('span, active', [('901-925', 14), ('1976-1000', 14), ('976-1000', 15)])
def test_search_must_repeat_the_last_range(site, local_server, span, active):
    client, category, _, page, responses = site
    full, tail, repeated = [page('iter_items_search_cut_off_at_1000', i) for i in range(3)]
    # Keep all 25 IDs, but present an incorrect range on the last response.
    repeated.cssselect('.pagination-page-info')[0].text = f'Displaying results {span} out of 1000 results.'
    repeated.cssselect('.pagination .active')[0][0].text = str(active)
    local_server.script(_reply(full), _reply(tail), _reply(repeated))
    rows = list(client.iter_items('sample', from_page=13))
    assert len(responses) == 3
    trace = check_list(rows, local_server.url, category, responses)
    with pytest.raises(SiteMismatch, match='search range'):
        check_search_limit(trace)


def test_missing_date_sort_on_filtered_page(site, local_server):
    client, category, _, page, responses = site
    listing = page('filter_no_remakes')
    listing.cssselect('.hdr-date a')[0].set('href', '/')
    local_server.script(_reply(listing))
    rows = list(client.iter_items_by_page(filter='1'))
    with pytest.raises(SiteMismatch, match='id header'):
        check_list(rows, local_server.url, category, responses)


def test_missing_magnet_identity(site, local_server):
    client, category, _, page, responses = site
    listing = page('iter_items_by_page')
    anchor = listing.xpath('//table/tbody/tr[1]//a[starts-with(@href,"magnet:")]')[0]
    anchor.set('href', 'magnet:?xt=urn:btih:broken')
    local_server.script(_reply(listing))
    rows = list(client.iter_items_by_page())
    with pytest.raises(SiteMismatch, match='magnet'):
        check_list(rows, local_server.url, category, responses)


def test_missing_and_zero_counts_on_one_page(site, local_server):
    client, _, _, page, responses = site
    listing = page('iter_items_by_page')
    row = listing.xpath('//table/tbody/tr')[0]
    row[5].text = '0'
    row[6].text = '-'
    row[7].text = 'Coming soon'
    local_server.script(_reply(listing))
    with pytest.warns(NyaaFormatWarning) as caught:
        rows = list(client.iter_items_by_page())
    assert sorted(w.message.field for w in caught if w.category is NyaaFormatWarning) == ['downloads', 'leechers']
    check_listing(rows, local_server.url, responses)
    rows[0] = replace(rows[0], leechers=0)
    with pytest.raises(SiteMismatch, match='leechers'):
        check_listing(rows, local_server.url, responses)


def test_paired_responses_allow_counter_changes_but_not_a_different_hash(site, local_server):
    client, _, _, _, responses = site
    name = 'nyaa' if isinstance(client, NyaaSiClient) else 'sukebei'
    path = cassette_path(f'test/client/test_upload_time.py::test_recorded_upload_pair[{name}]')
    listing, detail = map(_document, Cassette.load(path=path).responses)
    listing.xpath('//table/tbody/tr')[0][5].text = '99999'
    local_server.script(_reply(listing), _reply(detail))
    row = next(client.iter_items_by_page())
    item = client.get_resource(row.id)
    assert row.seeders != item.seeders
    check_pair(row, item, responses)
    # Each response remains internally valid, but the list now points to another torrent.
    anchor = listing.xpath('//table/tbody/tr[1]//a[starts-with(@href,"magnet:")]')[0]
    anchor.set('href', 'magnet:?xt=urn:btih:' + '0' * 40)
    local_server.script(_reply(listing), _reply(detail))
    row = next(client.iter_items_by_page())
    item = client.get_resource(row.id)
    with pytest.raises(SiteMismatch, match='list/detail info_hash'):
        check_pair(row, item, responses[2:])


@pytest.mark.parametrize('uppercase_from', [0, 20, 40])
def test_equivalent_magnet_topics(site, local_server, uppercase_from):
    client, category, _, _, responses = site
    name = 'nyaa' if isinstance(client, NyaaSiClient) else 'sukebei'
    path = cassette_path(f'test/client/test_upload_time.py::test_recorded_upload_pair[{name}]')
    listing, detail = map(_document, Cassette.load(path=path).responses)
    link, = detail.cssselect('.panel-footer a[href^="magnet:"]')
    digest = link.get('href').split('urn:btih:')[1][:40]
    displayed = digest[:uppercase_from] + digest[uppercase_from:].upper()
    value, = detail.xpath('//div[normalize-space(.)="Info hash:"]/following-sibling::div[1]/kbd')
    value.text = displayed
    encoded = b32encode(bytes.fromhex(digest)).decode('ascii')
    link.set('href', f'MAGNET:?dn=detail&xt=URN%3ABTIH%3A{encoded}')
    row_link = listing.xpath('//table/tbody/tr[1]//a[starts-with(@href,"magnet:")]')[0]
    row_link.set('href', f'magnet:?dn=row&xt=urn:other:tag&xt=urn:btih:{encoded.lower()}')
    local_server.script(_reply(listing), _reply(detail))
    row = next(client.iter_items_by_page())
    item = client.get_resource(row.id)
    assert item.info_hash == displayed
    check_list([row], local_server.url, category, responses[:1], limit=1)
    check_resource(item, local_server.url, category, responses[1:])
    check_pair(row, item, responses)
    # The returned spelling must still be the exact text displayed in the detail view.
    with pytest.raises(SiteMismatch, match='info_hash'):
        check_detail(replace(item, info_hash=displayed.swapcase()), local_server.url, responses[-1])


def test_optional_detail_links(site, local_server):
    client, category, resource_id, page, responses = site
    detail = page('get_resource_1')
    footer = detail.cssselect('.panel-footer')[0]
    for link in footer.xpath('.//a'):
        link.drop_tree()
    footer.append(html.fromstring('<a href="/help/download/faq">Help</a>'))
    local_server.script(_reply(detail))
    item = client.get_resource(resource_id)
    assert item.magnet_url is item.torrent_download_url is None
    check_resource(item, local_server.url, category, responses)
    invented = replace(item, torrent_download_url=f'{local_server.url}/download/{item.id}.torrent')
    with pytest.raises(SiteMismatch, match='torrent_download_url'):
        check_resource(invented, local_server.url, category, responses)


@pytest.mark.parametrize('heading, reason', [
    ('File list is not available for this torrent.', 'unavailable'),
    ('Too many files to display.', 'too_many_files'),
])
def test_file_list_messages(site, local_server, heading, reason):
    client, _, resource_id, page, responses = site
    detail = page('get_resource_1')
    files = detail.cssselect('.torrent-file-list')[0]
    files.getparent().cssselect('.panel-title')[0].text = heading
    files.drop_tree()
    local_server.script(_reply(detail))
    item = client.get_resource(resource_id)
    assert item.file_list_unavailable_reason == reason
    check_detail(item, local_server.url, responses[0])
    with pytest.raises(SiteMismatch, match='file list reason'):
        check_detail(replace(item, file_list_unavailable_reason=None), local_server.url, responses[0])
