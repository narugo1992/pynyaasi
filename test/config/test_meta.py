from pathlib import Path

import pytest
from packaging.requirements import Requirement

from pynyaasi.config.meta import __TITLE__


@pytest.mark.unittest
class TestConfigMeta:
    def test_title(self):
        assert __TITLE__ == 'pynyaasi'

    @pytest.mark.parametrize('python_version,too_old,minimum', [
        ('3.8', '1.25.11', '1.26.0'),
        ('3.9', '1.25.11', '1.26.0'),
        ('3.10', '1.25.11', '1.26.0'),
        ('3.11', '1.25.11', '1.26.0'),
        ('3.12', '1.26.4', '1.26.5'),
        ('3.13', '1.26.4', '1.26.5'),
        ('3.14', '1.26.4', '1.26.5'),
    ])
    def test_default_session_urllib3_requirement(self, python_version, too_old, minimum):
        # setup.py reads these runtime requirements even when a different Python builds the wheel.
        path = Path(__file__).resolve().parents[2] / 'requirements.txt'
        environment = {'python_version': python_version, 'python_full_version': python_version + '.0'}
        requirements = (Requirement(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip())
        active = [req.specifier for req in requirements if req.name.lower() == 'urllib3'
                  and (req.marker is None or req.marker.evaluate(environment))]
        assert len(active) == 1, 'Expected one direct urllib3 requirement for this Python version'
        versions = active[0]
        assert too_old not in versions
        assert minimum in versions
        assert '1.26.20' in versions
        assert '2.0.2' in versions
