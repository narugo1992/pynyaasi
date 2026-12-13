"""Exercise enum generation against the same fixed input on every run."""

import ast
import importlib
import runpy
from pathlib import Path

import pytest
from click.testing import CliRunner

from test.testings.cassette import cassette_path, make_vcr


@pytest.mark.unittest
# Apply the replay fixture's proxy isolation even when the rest of the suite uses live requests.
@pytest.mark.parametrize('nyaa_record_mode', ['none'])
@pytest.mark.parametrize('site, case', [('nyaasi', 'TestNyaasiClient'), ('sukebei', 'TestSukebeiClient')])
def test_sync_preserves_documented_enums(site, case, tmp_path):
    """Regenerating from a known site menu must preserve the published names, codes and docs."""
    reference = importlib.import_module(f'pynyaasi.{site}.enum')
    cli = importlib.import_module(f'tools.{site}.__main__').cli
    path = cassette_path(f'test/{site}/test_client.py::{case}::test_enums_match_the_site')
    # The live menu check detects site changes. Here both CLI runs need exactly the same menu.
    with make_vcr('none').use_cassette(path, allow_playback_repeats=True) as recording:
        for index in range(2):
            output = tmp_path / f'menu_{index}.py'
            played = recording.play_count
            result = CliRunner().invoke(cli, ['sync', '--output_file', str(output)])
            assert result.exit_code == 0, (result.output, result.exception)
            assert recording.play_count > played
            source = output.read_text(encoding='utf-8')
            assert source == Path(reference.__file__).read_text(encoding='utf-8')
            assert ast.get_docstring(ast.parse(source))
            generated = runpy.run_path(str(output))
            endpoint = f'{site.upper()}_ENDPOINT'
            assert generated[endpoint] == getattr(reference, endpoint)
            for name in ('FilterType', 'CategoryType'):
                assert generated[name].__doc__
                actual = [(entry.name, entry.value) for entry in generated[name]]
                expected = [(entry.name, entry.value) for entry in getattr(reference, name)]
                assert actual == expected
