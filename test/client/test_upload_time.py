"""Check upload instants on list rows and their detail records."""
import json
import os
import pickle
import subprocess
import sys
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from inspect import signature
from typing import get_type_hints
from urllib.parse import urlsplit

import pytest

from pynyaasi.client import ListItem, ResourceItem
from pynyaasi.nyaasi import CategoryType, NyaaSiClient
from pynyaasi.sukebei import SukebeiClient
from pynyaasi.utils import create_session
from test.testings.observations import check_pair


def _read_times(items, zone, *, local=True):
    # tzlocal caches the zone. Send only this test's objects to a fresh process, without repeating HTTP.
    script = """
import json
import pickle
import sys

for item in pickle.load(sys.stdin.buffer):
    utc = item.datetime_utc
    values = [utc.isoformat(), utc.timestamp()]
    if sys.argv[1] == 'local':
        values.extend([item.time, item.datetime.fold])
    print(json.dumps(values))
"""
    result = subprocess.run([sys.executable, '-W', 'error::DeprecationWarning', '-c', script,
                             'local' if local else 'utc'], env={**os.environ, 'TZ': zone},
                            input=pickle.dumps(items), stdout=subprocess.PIPE, check=True)
    return [json.loads(line) for line in result.stdout.splitlines()]


@pytest.mark.unittest
@pytest.mark.parametrize('client_class,query', [
    pytest.param(NyaaSiClient, 'EMBER Fire Force S03E19', id='nyaa'),
    pytest.param(SukebeiClient, 'Tina mercenaire DVDFRA', id='sukebei'),
])
def test_recorded_upload_pair(client_class, query):
    responses = []

    def record(response, **kwargs):
        responses.append(response)

    with create_session() as session:
        session.hooks['response'].append(record)
        client = client_class(session=session)
        row = next(client.iter_items_by_page(query))
        detail = client.get_resource(row.id)
        check_pair(row, detail, responses)
        assert row.id == detail.id
        assert row.timestamp == detail.timestamp
        assert row.datetime_utc == detail.datetime_utc
        for item in (row, detail):
            instant = item.datetime_utc
            assert isinstance(instant, datetime)
            assert instant.tzinfo is timezone.utc
            assert instant.utcoffset() == timedelta(0)
            assert instant.timestamp() == item.timestamp
            assert instant == item.datetime.astimezone(timezone.utc)
            assert item.time == item.datetime.isoformat()
        assert [urlsplit(r.url).path for r in responses] == ['/', f'/view/{row.id}']

    # Both 01:30 occurrences must retain their original offset and fold in New York.
    items = [replace(item, timestamp=t) for item in (row, detail) for t in (1730611800, 1730615400)]
    for zone, first, second, fold in [
        ('UTC', '05:30:00+00:00', '06:30:00+00:00', 0),
        ('Asia/Shanghai', '13:30:00+08:00', '14:30:00+08:00', 0),
        ('Asia/Kathmandu', '11:15:00+05:45', '12:15:00+05:45', 0),
        ('America/New_York', '01:30:00-04:00', '01:30:00-05:00', 1),
    ]:
        assert _read_times(items, zone) == [
            ['2024-11-03T05:30:00+00:00', 1730611800, '2024-11-03T' + first, 0],
            ['2024-11-03T06:30:00+00:00', 1730615400, '2024-11-03T' + second, fold],
        ] * 2, zone
    early, late = items[:2]
    assert early.datetime_utc < late.datetime_utc
    assert late.datetime_utc - early.datetime_utc == timedelta(hours=1)


@pytest.mark.unittest
def test_recorded_repeated_hour():
    # A real upload in the second 01:59. Its position in a category listing can change.
    resource = NyaaSiClient().get_resource(96319)
    assert resource.timestamp == 1257058740
    assert _read_times([resource], 'America/New_York') == [
        ['2009-11-01T06:59:00+00:00', 1257058740, '2009-11-01T01:59:00-05:00', 1],
    ]


@pytest.fixture(params=[ListItem, ResourceItem])
def manual_item(request):
    magnet = 'magnet:?xt=urn:btih:' + '0' * 40
    if request.param is ListItem:
        return ListItem(1, CategoryType.ANIME_RAW, 0, 'Example', 'https://nyaa.si/view/1',
                        None, magnet, '1 MiB', 1676778484, 1, 0, 0, False, False, False)
    return ResourceItem(1, CategoryType.ANIME_RAW, 'Example', '', None, magnet, '1 MiB',
                        1676778484, 1, 0, 0, False, False, False, '0' * 40, 'Anonymous', None, None, None)


@pytest.mark.unittest
def test_upload_constructor_compatibility(manual_item):
    cls = type(manual_item)
    fields = asdict(manual_item)
    assert 'datetime_utc' not in signature(cls).parameters
    assert 'datetime_utc' not in fields
    assert get_type_hints(cls.datetime_utc.fget)['return'] is datetime
    item = cls(**fields)
    assert item == manual_item
    before = item.datetime_utc
    with pytest.raises(AttributeError):
        item.datetime_utc = before
    item.timestamp += 1
    assert item.datetime_utc == before + timedelta(seconds=1)


@pytest.mark.unittest
@pytest.mark.parametrize('value,error', [('bad', TypeError), (float('nan'), ValueError)])
def test_invalid_manual_timestamp(manual_item, value, error):
    with pytest.raises(error):
        _ = replace(manual_item, timestamp=value).datetime_utc


@pytest.mark.unittest
@pytest.mark.parametrize('seconds,expected', [
    (0, '1970-01-01T00:00:00+00:00'),
    (1676778484.125, '2023-02-19T03:48:04.125000+00:00'),
    (1676778484.876543, '2023-02-19T03:48:04.876543+00:00'),
    (2147483647, '2038-01-19T03:14:07+00:00'),
])
def test_utc_preserves_seconds(manual_item, seconds, expected):
    instant = replace(manual_item, timestamp=seconds).datetime_utc
    assert instant.isoformat() == expected
    assert instant.timestamp() == seconds


@pytest.mark.unittest
def test_spring_gap(manual_item):
    items = [replace(manual_item, timestamp=t) for t in (1710053999, 1710054000)]
    assert _read_times(items, 'America/New_York') == [
        ['2024-03-10T06:59:59+00:00', 1710053999, '2024-03-10T01:59:59-05:00', 0],
        ['2024-03-10T07:00:00+00:00', 1710054000, '2024-03-10T03:00:00-04:00', 0],
    ]


@pytest.mark.unittest
def test_utc_without_local_zone(manual_item):
    assert _read_times([manual_item], 'NoSuchZone/Nowhere', local=False) == [
        ['2023-02-19T03:48:04+00:00', 1676778484],
    ]
