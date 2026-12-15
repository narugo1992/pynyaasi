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
| `live` | send site requests directly. Tests of controlled responses still use local copies or a loopback server. |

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

The same tests must pass in replay and in live mode. The [site checks](../testings/checks.py) cover
types, ranges, sort order and membership of the requested category. The [response checks](../testings/observations.py)
also compare the public results with the HTML from the **same request**.

* Read visible headings, sort links and cell spans independently. Check each row's category, links, status and
  counters in their actual columns. A count of zero and a missing count have different meanings.
* Locate detail panels by their roles. Compare each file and folder, or verify the displayed reason for an absent tree.
* Compare the same site's listing and detail by ID, hash and stable fields. Each counter belongs to its own response.
* Check the raw page boundaries and the first occurrence of each ID. A new upload can push a row onto the next page.
  The final search page may repeat and browse page 101 must still be refused.

[Altered pages](../client/test_live_checks.py) use copies of recorded HTML and simulated incorrect results.
They check that a shifted column or a missing tree would fail the suite. They never change the recordings.

## Weekly checks

[Live Test](../../.github/workflows/live.yml) runs `make live` on Python 3.8 and 3.14, one at a time.
Both jobs run even if the first fails. The command keeps site requests serial even when pytest worker
options are present. Unexpected `NyaaFormatWarning` instances fail this command.
Use `pytest.warns(NyaaFormatWarning)` and check the field when a test deliberately changes a response.
Ordinary `make unittest` runs on replay and the library keeps its usual warning policy.

The [live report](../../tools/live_report.py) prints test names without parameters, the site, the operation and
available identifiers. A check failure includes the invariant. A transport failure includes the exception type
and any HTTP status. The report omits queries, response text, exception messages and tracebacks.
Check the pytest exit code as well as the counts. An interruption can leave zero failures and an incomplete
run. The command fails if pytest fails or produces no test results.

Start with the reported test in replay. To examine a live failure privately, limit the run to the affected
test. For example, this command prints **unfiltered** pytest diagnostics. Keep the output out of public logs.

```shell
python -m pytest test/nyaasi/test_client.py -k test_iter_items_by_page --nyaa-record=live \
    -W error::pynyaasi.client.NyaaFormatWarning
```

Check connectivity before attributing a failure to a template change. When a page has changed, use a focused
`make record RANGE_DIR=...` in a separate worktree and inspect `git diff test/cassettes` before updating expectations.

## Recording

Record from a machine that reaches nyaa.si directly, and check `git status` and `git diff --stat` afterwards.
The recorder removes cookies and Cloudflare headers, but `grep -ri "cookie\|token" test/cassettes` is a good last look.
