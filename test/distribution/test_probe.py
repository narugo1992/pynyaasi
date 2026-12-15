"""Exercise the same isolated consumer that runs on installed packages."""

import json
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


@pytest.mark.unittest
@pytest.mark.parametrize('failure', [None, 'shadowed metadata', 'threaded lookup', 'caught lookup',
                                     'absent', 'unrecorded', 'directory', 'nonempty', 'duplicate'])
def test_installed_consumer(tmp_path, failure):
    from pynyaasi.config.meta import __VERSION__
    from tools.verify_distributions import create_environment

    python = create_environment(tmp_path / 'consumer')
    site = Path(subprocess.check_output(
        [str(python), '-I', '-c', 'import sysconfig; print(sysconfig.get_path("purelib"))'], text=True,
    ).strip())
    root = Path(__file__).resolve().parents[2]
    package = site / 'pynyaasi'
    shutil.copytree(root / 'pynyaasi', package, ignore=shutil.ignore_patterns('__pycache__'))
    info = site / f'pynyaasi-{__VERSION__}.dist-info'
    info.mkdir()
    (info / 'METADATA').write_text(
        f'Name: pynyaasi\nVersion: {__VERSION__}\nRequires-Python: >=3.8\n', encoding='utf-8',
    )
    marker = package / 'py.typed'
    marker.touch()
    record = 'pynyaasi/py.typed,,0\n'
    (info / 'RECORD').write_text('pynyaasi/__init__.py,,\n' + record * {
        'unrecorded': 0, 'duplicate': 2,
    }.get(failure, 1), encoding='utf-8')
    shadow = tmp_path / 'external'
    expected = 'py.typed'
    lookup = 'socket.getaddrinfo("127.0.0.1", 80, flags=socket.AI_NUMERICHOST)'
    if failure == 'shadowed metadata':
        shutil.copytree(info, shadow / info.name)
        expected = 'metadata came from'
    elif failure == 'threaded lookup':
        expected = 'socket.getaddrinfo'
        (package / '__init__.py').write_text(
            f'import socket, threading\nt = threading.Thread(target=lambda: {lookup})\nt.start()\nt.join()\n',
            encoding='utf-8',
        )
    elif failure == 'caught lookup':
        expected = 'socket.getaddrinfo'
        (package / '__init__.py').write_text(
            f'import socket\ntry:\n    {lookup}\nexcept SystemExit:\n    pass\n', encoding='utf-8',
        )
    elif failure in ('directory', 'absent'):
        marker.unlink()
        if failure == 'directory':
            marker.mkdir()
    elif failure == 'nonempty':
        marker.write_bytes(b'partial\n')
    # Keep the real test dependencies behind the consumer and the metadata-only directory.
    result = subprocess.run(
        [str(python), '-I', '-c',
         'import runpy, sys; sys.path.insert(0, sys.argv[1]); sys.path.extend(sys.argv[3:]); '
         'runpy.run_path(sys.argv[2], run_name="__main__")',
         str(shadow), str(root / 'tools' / 'installed_probe.py'), *sys.path],
        cwd=tmp_path, capture_output=True, text=True,
    )
    if failure is None:
        assert result.returncode == 0, result.stderr
        assert Path(json.loads(result.stdout)['type_marker']) == marker.resolve()
    else:
        assert result.returncode != 0, result.stdout
        assert expected in result.stderr, result.stderr
