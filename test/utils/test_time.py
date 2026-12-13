import json
import os
import subprocess
import sys
import warnings

import pytest

from pynyaasi.utils import unix_timestamp_to_datetime


@pytest.mark.unittest
@pytest.mark.parametrize('seconds', [0, 0.125, 946684800, 1676778484, 1676778484.876543, 2147483647])
def test_timestamp_is_aware_without_deprecation(seconds):
    with warnings.catch_warnings():
        warnings.simplefilter('error', DeprecationWarning)
        value = unix_timestamp_to_datetime(seconds)
    assert value.utcoffset() is not None
    assert value.timestamp() == seconds


@pytest.mark.unittest
@pytest.mark.parametrize('zone,seconds,expected,fold', [
    ('UTC', 1676778484, '2023-02-19T03:48:04+00:00', 0),
    ('Asia/Shanghai', 1676778484, '2023-02-19T11:48:04+08:00', 0),
    ('Asia/Kathmandu', 1676778484, '2023-02-19T09:33:04+05:45', 0),
    ('America/New_York', 1710053999, '2024-03-10T01:59:59-05:00', 0),
    ('America/New_York', 1710054000, '2024-03-10T03:00:00-04:00', 0),
    ('America/New_York', 1730611800, '2024-11-03T01:30:00-04:00', 0),
    ('America/New_York', 1730615400, '2024-11-03T01:30:00-05:00', 1),
])
def test_time_in_fresh_process(zone, seconds, expected, fold):
    # tzlocal caches the zone. Set TZ before the first import without changing the test runner's zone.
    script = """
import json
import sys
from pynyaasi.utils import unix_timestamp_to_datetime

value = unix_timestamp_to_datetime(int(sys.argv[1]))
print(json.dumps([value.isoformat(), value.timestamp(), value.fold]))
"""
    result = subprocess.run([sys.executable, '-c', script, str(seconds)], env={**os.environ, 'TZ': zone},
                            check=True, capture_output=True, text=True)
    assert json.loads(result.stdout) == [expected, seconds, fold]
