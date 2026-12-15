"""Protect the packaging checks without downloading dependencies during unit tests."""

import hashlib
import io
import stat
import subprocess
import sys
import tarfile
from zipfile import ZipFile, ZipInfo

import pytest

from pynyaasi.config.meta import __VERSION__
from tools import verify_distributions as dist


@pytest.fixture()
def archives(tmp_path):
    wheel = tmp_path / f'pynyaasi-{__VERSION__}-py3-none-any.whl'
    sdist = tmp_path / f'pynyaasi-{__VERSION__}.tar.gz'
    wheel.touch()
    sdist.touch()
    return wheel, sdist


@pytest.mark.unittest
def test_select_one_pair(tmp_path, archives):
    assert dist.artifacts(tmp_path) == archives
    (tmp_path / 'pynyaasi-1.0-2-py3-none-any.whl').touch()
    with pytest.raises(ValueError, match='wheel'):
        dist.artifacts(tmp_path)


@pytest.mark.unittest
def test_missing_archive(tmp_path, archives):
    archives[1].unlink()
    with pytest.raises(ValueError, match='sdist'):
        dist.artifacts(tmp_path)


@pytest.mark.unittest
@pytest.mark.parametrize('kind', ['wheel', 'sdist'])
@pytest.mark.parametrize('layout', ['valid', 'absent', 'submodule', 'nested', 'extra', 'duplicate',
                                    'directory', 'link', 'nonempty'])
def test_archive_typing_marker(archives, kind, layout):
    wheel, sdist = archives
    archive = wheel if kind == 'wheel' else sdist
    root = '' if kind == 'wheel' else f'pynyaasi-{__VERSION__}/'
    expected = root + 'pynyaasi/py.typed'
    submodule = root + 'pynyaasi/client/py.typed'
    names = {
        'absent': [], 'submodule': [submodule], 'nested': ['other/' + expected],
        'extra': [expected, submodule], 'duplicate': [expected, expected],
        'directory': [expected + '/'],
    }.get(layout, [expected])
    contents = b'partial\n' if layout == 'nonempty' else b''
    if kind == 'wheel':
        with ZipFile(archive, 'w') as package:
            package.writestr(root + 'pynyaasi/__init__.py', b'')
            for index, name in enumerate(names):
                entry = ZipInfo(name)
                if layout == 'link':
                    entry.external_attr = stat.S_IFLNK << 16
                if index and layout == 'duplicate':
                    with pytest.warns(UserWarning, match='Duplicate name'):
                        package.writestr(entry, contents)
                else:
                    package.writestr(entry, contents)
    else:
        with tarfile.open(archive, 'w:gz') as package:
            package.addfile(tarfile.TarInfo(root + 'pynyaasi/__init__.py'))
            for name in names:
                member = tarfile.TarInfo(name)
                member.size = len(contents)
                member.type = {'link': tarfile.SYMTYPE, 'directory': tarfile.DIRTYPE}.get(layout, tarfile.REGTYPE)
                package.addfile(member, io.BytesIO(contents))
    if layout == 'valid':
        dist.verify_type_marker(archive)
    else:
        with pytest.raises(ValueError, match=r'pynyaasi/py\.typed') as error:
            dist.verify_type_marker(archive)
        assert archive.name in str(error.value)


@pytest.mark.unittest
@pytest.mark.parametrize('options', [[], ['--check-types']])
def test_report_both_unreadable_archives(tmp_path, archives, options):
    pytest.importorskip('pip', minversion='23.0')
    wheel, sdist = archives
    result = subprocess.run(
        [sys.executable, '-I', str(dist.ROOT / 'tools/verify_distributions.py'), '--dist-dir', str(tmp_path), *options],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert f'Failed distribution checks: {wheel.name}, {sdist.name}' in result.stderr, result.stderr


@pytest.mark.unittest
@pytest.mark.parametrize('filename', ['pynyaasi-99.0.tar.gz', 'another-1.0.tar.gz'])
def test_wrong_distribution(tmp_path, archives, filename):
    archives[1].rename(tmp_path / filename)
    with pytest.raises(ValueError, match=filename):
        dist.artifacts(tmp_path)


@pytest.mark.unittest
def test_installation_report_identifies_the_local_archive(archives):
    wheel, sdist = archives
    wheel.write_bytes(b'first build')
    info = {'url': wheel.as_uri(), 'archive_info': {'hashes': {'sha256': hashlib.sha256(b'first build').hexdigest()}}}
    report = {'install': [{'metadata': {'name': 'requests'}},
                          {'metadata': {'name': 'pynyaasi'}, 'download_info': info}]}
    dist.verify_download(wheel, report)
    sdist.write_bytes(wheel.read_bytes())
    with pytest.raises(ValueError, match='archive') as wrong_path:
        dist.verify_download(sdist, report)
    assert wheel.as_uri() in str(wrong_path.value)
    wheel.write_bytes(b'second build')
    with pytest.raises(ValueError, match='archive') as wrong_digest:
        dist.verify_download(wheel, report)
    assert info['archive_info']['hashes']['sha256'] in str(wrong_digest.value)


@pytest.mark.unittest
def test_legacy_pip_digest_is_verified(archives):
    wheel, _ = archives
    sha = hashlib.sha256(b'').hexdigest()
    archive_info = {'hash': 'sha256=' + sha}
    info = {'url': wheel.as_uri(), 'archive_info': archive_info}
    report = {'install': [{'metadata': {'name': 'pynyaasi'}, 'download_info': info}]}
    dist.verify_download(wheel, report)
    archive_info['hash'] = 'md5=' + sha
    with pytest.raises(ValueError, match='archive'):
        dist.verify_download(wheel, report)
    archive_info.update(hash='sha256=' + sha, hashes={'sha256': '0' * 64})
    with pytest.raises(ValueError, match='archive'):
        dist.verify_download(wheel, report)


@pytest.mark.unittest
def test_same_version_still_needs_the_current_sources(tmp_path):
    source = tmp_path / 'checkout' / 'pynyaasi'
    installed = tmp_path / 'site-packages' / 'pynyaasi'
    for root in (source, installed):
        (root / 'client').mkdir(parents=True)
        (root / '__init__.py').touch()
        (root / 'client' / 'size.py').write_text('value = 1', encoding='utf-8')
    origins = {'pynyaasi': str(installed / '__init__.py')}
    dist.verify_sources(source, origins)

    # Even modules not loaded during session creation belong to the same build.
    module = installed / 'client' / 'size.py'
    module.write_text('value = 2', encoding='utf-8')
    with pytest.raises(ValueError, match='size.py'):
        dist.verify_sources(source, origins)
    module.unlink()
    with pytest.raises(ValueError, match='size.py'):
        dist.verify_sources(source, origins)
    (source / 'client' / 'size.py').unlink()
    module.touch()
    with pytest.raises(ValueError, match='size.py'):
        dist.verify_sources(source, origins)


@pytest.mark.unittest
def test_installed_stub_cannot_mask_inline_annotations(tmp_path):
    source = tmp_path / 'checkout'
    installed = tmp_path / 'site-packages' / 'pynyaasi'
    for root in (source, installed):
        root.mkdir(parents=True)
        (root / '__init__.py').write_text('value: int = 1\n', encoding='utf-8')
    (installed / '__init__.pyi').write_text('value: str\n', encoding='utf-8')
    with pytest.raises(ValueError, match='__init__.pyi'):
        dist.verify_sources(source, {'pynyaasi': str(installed / '__init__.py')})


@pytest.mark.unittest
def test_reject_mixed_package_paths(tmp_path):
    (tmp_path / '__init__.py').touch()
    origins = {'pynyaasi': str(tmp_path / '__init__.py'),
               'pynyaasi.utils.session': str(tmp_path / 'other' / 'session.py')}
    with pytest.raises(ValueError, match='pynyaasi.utils.session'):
        dist.verify_sources(tmp_path, origins)


@pytest.mark.unittest
def test_empty_consumer_can_start(tmp_path):
    # The current Python may itself be a venv using a relocatable interpreter.
    target = tmp_path / 'empty consumer'
    python = dist.create_environment(target)
    subprocess.run([str(python), '-I', '-c',
                    'import encodings, importlib.metadata, sys; from pathlib import Path; '
                    'assert Path(sys.prefix).samefile(sys.argv[1]); '
                    'assert not list(importlib.metadata.distributions())', str(target)], check=True)


@pytest.mark.unittest
def test_existing_environment_is_never_reused(archives, tmp_path):
    with pytest.raises(FileExistsError):
        dist.install_artifact(archives[0], tmp_path, [])


@pytest.mark.unittest
def test_checkout_metadata_cannot_satisfy_the_install(archives, tmp_path, monkeypatch):
    # Only the optional packaging controller needs pip. This wheel has no
    # dependencies, so even the real installer can exercise the case offline.
    pytest.importorskip('pip', minversion='23.0')
    wheel, _ = archives
    metadata = f'Metadata-Version: 2.1\nName: pynyaasi\nVersion: {__VERSION__}\n'
    info = f'pynyaasi-{__VERSION__}.dist-info'
    with ZipFile(wheel, 'w') as package:
        package.writestr(f'{info}/METADATA', metadata)
        package.writestr(f'{info}/WHEEL', 'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
        package.writestr(f'{info}/RECORD', '')
    checkout = tmp_path / 'checkout'
    egg = checkout / 'pynyaasi.egg-info'
    egg.mkdir(parents=True)
    (egg / 'PKG-INFO').write_text(metadata, encoding='utf-8')
    monkeypatch.setenv('PYTHONPATH', str(checkout))

    python = dist.install_artifact(wheel, tmp_path / 'consumer')
    result = subprocess.check_output(
        [str(python), '-I', '-c', 'from importlib.metadata import version; print(version("pynyaasi"))'], text=True,
    )
    assert result.strip() == __VERSION__


@pytest.fixture()
def metadata_case():
    requirements = ['hbutils>=0.9.1', 'requests>=2.20', 'urllib3>=1.26.0; python_version < "3.12"',
                    'urllib3>=1.26.5; python_version >= "3.12"', 'pyquery', 'lxml', 'tzlocal>=5.0.0']
    report = {
        'name': 'pynyaasi', 'version': '1.2.3', 'module_version': '1.2.3', 'requires_python': '>=3.8',
        'requires_dist': requirements[::-1] + ['pytest>=8; extra == "test"'],
        'extras': ['test'],
        'requests': '2.31.0', 'urllib3': '1.26.5',
    }
    return report, requirements


@pytest.mark.unittest
def test_direct_dependency(metadata_case):
    report, expected = metadata_case
    dist.verify_metadata(report, '1.2.3', expected)
    missing = dict(report, requires_dist=[s for s in report['requires_dist'] if s != 'lxml'])
    with pytest.raises(ValueError, match='lxml'):
        dist.verify_metadata(missing, '1.2.3', expected)
    with pytest.raises(ValueError, match='lxml'):
        dist.verify_metadata(missing, '1.2.3', [s for s in expected if s != 'lxml'])


@pytest.mark.unittest
def test_changed_marker_on_another_platform(metadata_case):
    report, expected = metadata_case
    report['requires_dist'] = ['lxml; sys_platform != "win32"' if s == 'lxml' else s for s in expected]
    with pytest.raises(ValueError, match='lxml'):
        dist.verify_metadata(report, '1.2.3', expected)


@pytest.mark.unittest
def test_inactive_pin_is_not_an_optional_extra(metadata_case):
    report, expected = metadata_case
    report['requires_dist'].append('requests==2.31.0; extra == "test"')
    dist.verify_metadata(report, '1.2.3', expected)
    report['requires_dist'].append('requests==2.31.0; sys_platform == "win32"')
    with pytest.raises(ValueError, match='requests'):
        dist.verify_metadata(report, '1.2.3', expected)


@pytest.mark.unittest
@pytest.mark.parametrize('change', [
    {'name': 'another'}, {'version': '0.1'}, {'module_version': '0.1'},
    {'requires_python': '>=3.9'}, {'requires_python': None},
])
def test_wrong_metadata(metadata_case, change):
    report, expected = metadata_case
    with pytest.raises(ValueError, match='metadata'):
        dist.verify_metadata({**report, **change}, '1.2.3', expected)


@pytest.mark.unittest
@pytest.mark.parametrize('change', [
    ['urllib3>=1.25'], ['urllib3>=1.26.0', 'urllib3>=1.26.5'], ['urllib3>=1.26.5; extra == "test"'],
])
def test_runtime_requirements_respect_markers(metadata_case, change):
    report, expected = metadata_case
    report['requires_dist'] = [s for s in expected if not s.startswith('urllib3')] + change
    with pytest.raises(ValueError, match='urllib3'):
        dist.verify_metadata(report, '1.2.3', expected)


@pytest.mark.unittest
def test_floor_must_be_the_installed_pair(metadata_case):
    report, expected = metadata_case
    dist.verify_metadata(report, '1.2.3', expected, ('requests==2.31.0', 'urllib3==1.26.5'))
    with pytest.raises(ValueError, match='urllib3'):
        dist.verify_metadata(report, '1.2.3', expected, ('requests==2.31.0', 'urllib3==1.26.0'))


@pytest.mark.unittest
@pytest.mark.parametrize('version, floor, rejected', [
    ((3, 8), '1.26.0', ('1.25.11',)), ((3, 11), '1.26.0', ('1.25.11',)),
    ((3, 12), '1.26.5', ('1.26.0', '1.26.4')), ((3, 14), '1.26.5', ('1.26.0', '1.26.4')),
])
def test_urllib3_boundary(version, floor, rejected):
    assert dist.urllib3_bounds(version) == (floor, rejected)


@pytest.mark.unittest
def test_conflict_has_a_cause():
    log = """The conflict is caused by:
    The user requested urllib3==1.26.4
    requests 2.31.0 depends on urllib3<3 and >=1.21.1
    pynyaasi 0.2.1 depends on urllib3>=1.26.5; python_version >= "3.12"

ERROR: ResolutionImpossible: for help visit the documentation"""
    assert dist.is_project_conflict(1, log, '1.26.4', '1.26.5')
    assert not dist.is_project_conflict(0, log, '1.26.4', '1.26.5')
    assert not dist.is_project_conflict(1, 'Read timed out', '1.26.4', '1.26.5')
    assert not dist.is_project_conflict(1, 'ERROR: Failed building wheel', '1.26.4', '1.26.5')
    assert not dist.is_project_conflict(1, log.replace('pynyaasi', 'not-pynyaasi'), '1.26.4', '1.26.5')
    assert not dist.is_project_conflict(1, log, '1.26.0', '1.26.5')
    assert not dist.is_project_conflict(1, log, '1.26.4', '1.26.0')
    assert not dist.is_project_conflict(1, log.replace('1.26.5', '1.26.50'), '1.26.4', '1.26.5')
