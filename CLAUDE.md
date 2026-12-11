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

Docstrings are reStructuredText (not Google or NumPy style) and are part of the change, not an afterthought.

- Every public module, class, function and method has a one line summary, then the explanation of what and *why*.
- `:param x:` and `:type x:` for each parameter (`, optional` and the default in the text for optional ones),
  `:return:` and `:rtype:`, and `:raises ExceptionType:` for each exception a caller can see.
- Cross-reference with roles (`:class:`, `:func:`, `:meth:`), inline code with double backticks.
- Add an `Example::` for public API. An example written with `>>>` must really run, never hide a failing one with
  `+SKIP`. An example which needs the network is written as a plain `.. code-block:: python` instead.
- Changing behavior means updating its docstring, the page under `docs/source/` that describes it, and the README
  when it shows the behavior. Stale prose is a defect.
- Public API changes: run `make rst_auto` and commit the regenerated `docs/source/api_doc/` with the code.
- Build the docs the way Read the Docs does before pushing a docs change: `make docs` (or the `Docs Build` workflow).
  It must end with no warnings.

## Commands to run before every commit

| Command | When |
| --- | --- |
| `make unittest` | any change under `pynyaasi/` or `test/` |
| coverage check above | the same, the touched code must be at 100% |
| `make rst_auto` | any change to code or the public API, commit what it generates |
| `make docs` | any change to a docstring or to `docs/` |
| `make live` | a change in parsing or paging, to see it against the real sites |

Say in the pull request which of them ran and what they printed. Say why a command does not apply rather than skipping it
silently.

## Git, GitHub and CI

- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; pull request descriptions end
  with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`. Use `Closes #N` for each issue a PR resolves.
- GitHub identity: prefix `gh` with the token of the matching account, never switch the global active account:
  `GH_TOKEN=$(gh auth token -u narugo1992) gh ...`
- Work in a `git worktree` per pull request, one branch per pull request, branched from `main`.
- Keep issue #9 (the tracking issue) up to date: change the `Status` column of the rows you work on.
- Never write the address of a remote test machine into public text, say "a GCP VM".
- Runners are pinned to fixed images in `.github/workflows/`. Do not move them to `*-latest`.
