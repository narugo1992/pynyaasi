"""Validate the output format of the installed-consumer checks without running mypy."""

import json
import subprocess

import pytest

from tools import verify_distributions as dist


@pytest.fixture()
def diagnostics():
    # The two reveal_type notes and every intentional misuse in the installed examples.
    rows = {}
    for line, name in [(6, 'ListItem'), (7, 'ResourceItem')]:
        rows['invalid_result.py', line] = dict(file='invalid_result.py', line=line, severity='note', code='misc',
                                               message=f'Revealed type is "pynyaasi.client.client.{name}"')
    for file, codes in [
        ('invalid_result.py', ['assignment', 'attr-defined']),
        ('invalid_optional.py', ['operator', 'union-attr', 'union-attr', 'union-attr']),
        ('invalid_time.py', ['assignment', 'assignment', 'misc', 'misc']),
        ('invalid_options.py', ['arg-type'] * 13),
        ('invalid_tree.py', ['assignment'] * 4),
    ]:
        for line, code in enumerate(codes, 8):
            rows[file, line] = dict(file=file, line=line, code=code, severity='error', message='intentional misuse')
    for line, name in [(10, 'ListItem'), (11, 'ResourceItem')]:
        rows['invalid_time.py', line]['message'] = f'Property "datetime_utc" defined in "{name}" is read-only'
    return rows


def _result(rows, rc=1, stderr=''):
    return subprocess.CompletedProcess(['mypy'], rc, '\n'.join(map(json.dumps, rows)) + '\n', stderr)


@pytest.mark.unittest
def test_installed_type_reports(diagnostics):
    dist.verify_type_diagnostics(_result([], rc=0), negative=False)
    dist.verify_type_diagnostics(_result(reversed(diagnostics.values())), negative=True)


@pytest.mark.unittest
@pytest.mark.parametrize('change', [
    {'file': 'public.py'}, {'line': 2}, {'code': 'import-untyped'}, {'severity': 'note'},
])
def test_unrelated_error_cannot_replace_the_missing_field(diagnostics, change):
    # An import can also fail with attr-defined, even in the same file.
    diagnostics['invalid_result.py', 9].update(change)
    with pytest.raises(ValueError, match='diagnostics'):
        dist.verify_type_diagnostics(_result(diagnostics.values()), negative=True)


@pytest.mark.unittest
@pytest.mark.parametrize('change', ['missing', 'extra', 'duplicate', 'no errors', 'missing note', 'wrong property', 'Any'])
def test_incomplete_type_reports(diagnostics, change):
    if change == 'missing':
        diagnostics.pop(('invalid_options.py', 20))
    elif change == 'extra':
        diagnostics['extra'] = dict(diagnostics['invalid_result.py', 8], line=1, code='import-untyped')
    elif change == 'duplicate':
        diagnostics['extra'] = diagnostics['invalid_options.py', 20]
    elif change == 'no errors':
        diagnostics.clear()
    elif change == 'missing note':
        diagnostics.pop(('invalid_result.py', 7))
    elif change == 'wrong property':
        diagnostics['invalid_time.py', 10]['message'] = 'Unexpected property diagnostic'
    else:
        diagnostics['invalid_result.py', 6]['message'] = 'Revealed type is "Any"'
    with pytest.raises(ValueError, match='diagnostics'):
        dist.verify_type_diagnostics(_result(diagnostics.values()), negative=True)


@pytest.mark.unittest
@pytest.mark.parametrize('negative, status, stderr', [
    (False, 1, ''), (True, 0, ''), (True, 2, 'internal error'), (True, 1, 'tool failure'),
])
def test_unexpected_checker_exit(diagnostics, negative, status, stderr):
    result = _result(diagnostics.values(), rc=status, stderr=stderr)
    with pytest.raises(ValueError, match='mypy'):
        dist.verify_type_diagnostics(result, negative=negative)


@pytest.mark.unittest
def test_diagnostics_on_valid_code(diagnostics):
    with pytest.raises(ValueError, match='diagnostics'):
        dist.verify_type_diagnostics(_result(diagnostics.values(), rc=0), negative=False)
