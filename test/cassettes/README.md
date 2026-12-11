# Cassettes

The tests of `pynyaasi` run against **recorded traffic** of nyaa.si and sukebei.nyaa.si. The first run against the real
sites wrote these files, every later run (CI included) replays them without touching the network.
`pynyaasi` itself runs for real, only the HTTP answers are recorded, so a change of the library shows up as a failing test.

```
test/cassettes/<module path>/<Class>.<test>[<param>].yaml     one cassette per test
```

## Modes

`pytest --nyaa-record=<mode>` (or the environment variable `PYNYAASI_VCR_MODE`):

| mode | behaviour |
| --- | --- |
| `none` (default) | replay only. A request that the cassette does not know **fails the test**, and a test without a cassette cannot reach the network. This is CI. |
| `new` | replay what exists, record what is missing. |
| `rewrite` | delete and record again the cassette of every test that runs. |
| `live` | no cassettes at all, talk to the real sites. This is what the weekly `live.yml` workflow runs. |

```shell
# replay (CI)
make unittest
# record every cassette again / only those of nyaa.si
make record
make record RANGE_DIR=nyaasi
# run against the real sites
make live
```

## What the tests assert

The very same tests must pass in replay **and** in live mode. So

* what does not change (the title, files, size, hash, category and upload time of an old torrent) is asserted exactly;
* what changes (which torrents match a search, seeders, leechers, downloads, comments) is only checked by its shape:
  types, ranges, order, membership of the requested category, ... see `test/testings/checks.py`.

When `live` fails and `none` passes, a site or a dependency changed: look at the diff of a fresh recording
(`make record`, then `git diff test/cassettes`) before updating any expectation.

## Recording

Record from a machine that reaches nyaa.si directly, and check `git status` and `git diff --stat` afterwards.
The recorder removes cookies and Cloudflare headers, but `grep -ri "cookie\|token" test/cassettes` is a good last look.
