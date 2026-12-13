# CLAUDE.md

`AGENTS.md` is a symbolic link to this file, edit only `CLAUDE.md`.

Guidance for AI agents and humans working on `pynyaasi`, a client of nyaa.si and sukebei.nyaa.si. The rules are adapted
from [pyfcstm](https://github.com/HansBug/pyfcstm), which has the longer original.

## Principles

- Requirements before implementation, behavior before code, verification before completion. Nothing that has not been
  run may be reported as done.
- Prefer the smallest verifiable change. One pull request may close several issues, but only when they belong together
  (same function, same root cause). Do not fold unrelated refactors into it.
- Follow the existing architecture, naming, tests and tooling. Do not start a parallel style.
- Name things after the behavior they implement. **Do not put issue or PR numbers, roadmap phases or review rounds
  into identifiers, runtime messages, test ids, docstrings or code comments.** Where a *document* must refer to a
  work item, use an explicit hyperlink.
- Do not catch broad exceptions. Name the exact class (`requests.HTTPError`, `ValueError`), say in a comment which call
  produces it, and let everything else propagate.

## Test-driven development

1. Write the test first, run it and **see it fail for the right reason** (against the unfixed code).
2. Write the smallest change that makes it pass.
3. Refactor with the tests green.

A bug fix therefore always arrives with a test which fails on the old code. Say in the pull request how that was checked.

### What the tests may do

Tests go through the public API and the normal usage chain: `client.iter_items(...)`, `client.get_resource(...)`,
`SizeProxy`, the enums. They protect behavior that a real caller can reach.

- Do not forge internal state (`object.__new__`, writing `__dict__`), do not assert private helpers, do not
  monkeypatch internals only to reach a branch. If a line cannot be reached through any public path, delete it instead of
  inventing a way to reach it.
- Subclassing a client to feed it pages is fine, it is the extension point. Faking what the network really does
  (a 403, a timeout, a repeated page) is fine too.
- Anything that talks to the sites goes through the vcrpy cassettes, see [test/cassettes/README.md](test/cassettes/README.md).
  Record with `make record`, and every such test must also pass with `--nyaa-record=live`.
- Assert what is stable exactly and what is volatile (counters, which torrents match) by shape, see
  [test/testings/checks.py](test/testings/checks.py).
- Mark tests with `@pytest.mark.unittest`. Never depend on files ignored by git.

### Coverage

**Every line and every branch that a change adds or touches must be covered, 100%.** `codecov.yml` enforces a patch
target of 100% and the unit tests run with `--cov-branch`. Check it yourself before pushing:

```shell
python -m pytest test --cov=pynyaasi --cov-branch --cov-report=term-missing
```

A partial branch (`291->288`) in a file you touched is yours to explain or fix.

## Docstrings and documentation

Write English reStructuredText for every public module, class, function, method and property, including constructors
and special methods that readers use. Start with a one-line summary. Explain the purpose, observable behavior and
edge cases. Use Sphinx roles such as `:class:`, `:func:` and `:meth:` for references and double backticks for inline code.

- Pair `:param name:` with `:type name:` for every argument except `self` and `cls`. Give each default in the
  description and mark the type `, optional`. Put one complete constructor parameter table on the class or its
  `__init__`. Pair `:return:` with `:rtype:` for methods and functions that have a return contract. Document each
  caller-visible exception and its trigger with `:raises ExceptionType:`. For iterators, explain when errors occur.
- Pair `:ivar name:` and `:vartype name:` for instance fields. Check names, units, origins and possible missing values
  against the public objects. Describe class configuration, computed properties and constructor-only arguments
  separately. The structure checks in [test/docs](test/docs/) compare the documentation with source definitions.
- Give public APIs practical `Example::` blocks with explicit imports and stable output. Simple properties and
  protocol methods may share a class example. Each group must run in a fresh interpreter. Avoid hidden objects,
  shared files and environment-dependent results. Keep `+SKIP` and known-failure lists out of the examples.
- Keep real site calls in plain `.. code-block:: python` blocks and cover them with recordings and live checks.
  Use explicit `.. doctest::` or paired `.. testcode::` and `.. testoutput::` directives for offline tutorials.
  Each block or pair is one pytest item. Include its imports and setup so that `--lf` can rerun it on its own.
  Leave directive options and group names out. Plain code blocks and unmarked prompts are for display only.
- When behavior changes, update the docstring, tutorial, relevant README examples and generator sources together.
  For generated enums, run both sync commands and check the output. Commit updated API pages with the code.
  Resolve every internal reference. Any strict-build exception must name an exact external target or type marker.

## Commands to run before every commit

Install `requirements.txt`, `requirements-test.txt` and `requirements-tools.txt` for tests. Use `requirements.txt`
and `requirements-doc.txt` for documentation. [Code Test](.github/workflows/test.yml) runs the package doctests
on every platform and the tutorials in a separate environment on Ubuntu with Python 3.12. Both checks are required.
The package uses pytest's doctest plugin. [Sybil](docs/source/conftest.py) collects the tutorial blocks for pytest.
The full tutorial command also rebuilds the demo and checks the Sphinx doctest report for passes on the quick start,
item fields and network pages. Empty runs fail. CI rejects tracked changes and new untracked files after the tests.

For focused runs, pass `DOCTEST_ARGS='-k SizeProxy -x'` to `make doctest`. Use
`make docs_doctest DOCS_DOCTEST_SCOPE=docs/source/tutorials/network` for one directory, or select a single RST file.
`make docs_doctest DOCS_DOCTEST_ARGS='-k network -x'` filters by name. You can also run
`pytest docs/source/tutorials/network/index.rst -q` directly. Focused tutorial runs use pytest only.
Run both unfiltered targets before submitting changes to the examples.

| Command | When |
| --- | --- |
| `make unittest` | Changes under `pynyaasi/`, `test/` or the tools they exercise |
| Coverage command above | Same changes, with 100% of touched lines and branches covered |
| `make doctest` | Package, example or checker changes. Use `DOCTEST_SCOPE=pynyaasi/client/size.py` for a focused run before the full check |
| `make docs_doctest` | Tutorial, demo or documentation builder changes |
| `make rst_auto` | Code or public API changes. Commit regenerated pages and check for untracked output |
| `make docs SPHINXOPTS="-n -W --keep-going"` | Docstrings, documentation and README API links. Require a warning-free build |
| `make live` | Parsing, paging or site-dependent coverage changes. Use `make record` for new or changed site cases |

Report the commands and results in the PR. Include test and example counts, independent runs, line and branch
coverage, generated file changes, documentation warnings and applicable live results. Identify negative controls
that failed before the fix and explain why any check did not apply.

## Git, GitHub and CI

- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; pull request descriptions end
  with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`. Use `Closes #N` for each issue a PR resolves.
- GitHub identity: prefix `gh` with the token of the matching account, never switch the global active account:
  `GH_TOKEN=$(gh auth token -u narugo1992) gh ...`
- Work in a `git worktree` per pull request, one branch per pull request, branched from `main`.
- Keep issue #9 (the tracking issue) up to date: change the `Status` column of the rows you work on.
- Never write the address of a remote test machine into public text, say "a GCP VM".
- Runners are pinned to fixed images in `.github/workflows/`. Do not move them to `*-latest`.
