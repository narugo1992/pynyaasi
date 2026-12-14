"""Exercise the same isolated consumer that runs on installed packages."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.unittest
def test_mixed_source_and_install(tmp_path):
    from tools.installed_probe import verify_origins

    pure = tmp_path / 'lib' / 'site-packages'
    native = tmp_path / 'lib64' / 'site-packages'
    paths = {'pynyaasi': pure / 'pynyaasi' / '__init__.py',
             'pynyaasi.utils.session': native / 'pynyaasi' / 'utils' / 'session.py'}
    verify_origins(paths, [pure, native])
    paths['pynyaasi.utils.session'] = pure / '..' / 'site-packages-old' / 'pynyaasi' / 'utils' / 'session.py'
    with pytest.raises(ValueError, match=r'pynyaasi\.utils\.session'):
        verify_origins(paths, [pure, native])


@pytest.mark.unittest
@pytest.mark.parametrize('initialization, expected', [
    ('', 'outside the installation'),
    ('from pynyaasi.utils import configure_http_backend\nconfigure_http_backend(lambda: None)',
     'requests.Session'),
    ('''import socket
try:
    socket.getaddrinfo("127.0.0.1", 80, flags=socket.AI_NUMERICHOST)
except RuntimeError:
    pass
''', 'socket.getaddrinfo'),
])
def test_probe_rejects_broken_imports(tmp_path, initialization, expected):
    root = Path(__file__).resolve().parents[2]
    # Model a source copy ahead of the installed files, even with an isolated interpreter.
    package = tmp_path / 'source' / 'pynyaasi'
    shutil.copytree(root / 'pynyaasi', package, ignore=shutil.ignore_patterns('__pycache__'))
    (package / '__init__.py').write_text(initialization, encoding='utf-8')
    result = subprocess.run(
        [sys.executable, '-I', '-c',
         'import runpy, sys; sys.path.insert(0, sys.argv[1]); runpy.run_path(sys.argv[2], run_name="__main__")',
         str(package.parent), str(root / 'tools' / 'installed_probe.py')],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode != 0, result.stdout
    assert expected in result.stderr, result.stderr
