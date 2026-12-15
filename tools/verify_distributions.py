"""Verify a single release build from the perspective of a downstream user.

The controller reads the source version and requirements without importing the
checkout. Only the isolated probe runs inside each new installation.
"""

import argparse
import hashlib
import json
import os
import re
import runpy
import stat
import subprocess
import sys
import tarfile
import traceback
import venv
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Any, Mapping, Sequence, Tuple

from packaging.markers import Marker
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name, parse_sdist_filename, parse_wheel_filename
from packaging.version import Version


ROOT = Path(__file__).resolve().parents[1]
VERSION = runpy.run_path(str(ROOT / 'pynyaasi/config/meta.py'))['__VERSION__']
PIP = [sys.executable, '-I', '-m', 'pip', '--isolated', '--disable-pip-version-check', '--no-input']
REQUESTS_PIN = 'requests==2.31.0'


def artifacts(directory: Path) -> Tuple[Path, Path]:
    """
    Locate the unique wheel and source archive for this revision.

    :param directory: Directory containing the output of the build.
    :type directory: pathlib.Path
    :return: Absolute wheel and sdist paths, in that order.
    :rtype: tuple[pathlib.Path, pathlib.Path]
    :raises ValueError: A format is missing, ambiguous or for the wrong release.

    Example after building both packages::

        >>> wheel, source = artifacts(Path('dist'))
    """
    def select(kind, pattern, parse):
        matches = list(directory.resolve().glob(pattern))
        if len(matches) != 1:
            raise ValueError(f'Expected one {kind} in {directory}, found {matches}')
        archive = matches[0]
        if parse(archive.name)[:2] != ('pynyaasi', Version(VERSION)):
            raise ValueError(f'Expected pynyaasi {VERSION}, found {archive.name}')
        return archive

    return select('wheel', '*.whl', parse_wheel_filename), select('sdist', '*.tar.gz', parse_sdist_filename)


def verify_type_marker(archive: Path) -> None:
    """
    Require one empty, regular typing marker at the package root before installation.

    Checking each archive directly catches a missing marker even if the build
    backend happens to recreate it when installing the source distribution.

    :param archive: Wheel or source archive selected by :func:`artifacts`.
    :type archive: pathlib.Path
    :return: Nothing on success.
    :rtype: None
    :raises ValueError: The marker is missing, duplicated, misplaced or invalid.
    :raises zipfile.BadZipFile: The wheel cannot be read.
    :raises tarfile.ReadError: The source archive cannot be read.

    Example after building both packages::

        >>> for path in artifacts(Path('dist')):
        ...     verify_type_marker(path)
    """
    expected = 'pynyaasi/py.typed'
    if archive.suffix == '.whl':
        with zipfile.ZipFile(archive) as wheel:
            # ZIP producers can omit the Unix file type bits.
            markers = [(item.filename, item.file_size, stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG))
                       for item in wheel.infolist() if PurePosixPath(item.filename).name == 'py.typed']
    else:
        expected = f'pynyaasi-{VERSION}/{expected}'
        with tarfile.open(archive, 'r:gz') as source:
            markers = [(item.name, item.size, item.isfile())
                       for item in source if PurePosixPath(item.name).name == 'py.typed']
    if markers != [(expected, 0, True)]:
        raise ValueError(f'{archive.name}: expected one empty file at {expected}, found {markers}')


def verify_download(archive: Path, report: Mapping[str, Any]) -> None:
    """
    Confirm pip used the specified archive, even for a rebuild with the same name.

    :param archive: Local archive passed to pip.
    :type archive: pathlib.Path
    :param report: Parsed pip installation report.
    :type report: dict
    :return: Nothing on success.
    :rtype: None
    :raises ValueError: The installed project has a different origin or digest.
    """
    def identity(info):
        # pip 23.0 reports only the singular algorithm=digest field.
        data = info['archive_info']
        if 'hashes' in data:
            return info['url'], 'sha256=' + data['hashes'].get('sha256', '')
        return info['url'], data.get('hash')

    sources = [identity(entry['download_info']) for entry in report['install']
               if entry['metadata']['name'] == 'pynyaasi']
    digest = 'sha256=' + hashlib.sha256(archive.read_bytes()).hexdigest()
    if sources != [(archive.as_uri(), digest)]:
        raise ValueError(f'Expected archive {archive} ({digest}), pip reported {sources}')


def verify_sources(source: Path, origins: Mapping[str, str]) -> None:
    """
    Compare installed Python sources and stubs with this checkout, including unused modules.

    Multiple revisions can share a version during development. Even an extra
    stub can override the inline annotations without changing the runtime code.

    :param source: The package directory in the checkout.
    :type source: pathlib.Path
    :param origins: Resolved paths reported by the isolated consumer.
    :type origins: Mapping[str, str]
    :return: Nothing on success.
    :rtype: None
    :raises ValueError: A module loaded from the wrong path or the file inventories differ.
    """
    installed = Path(origins['pynyaasi']).parent
    for name, origin in origins.items():
        module = installed.joinpath(*name.split('.')[1:])
        if Path(origin) not in {module.with_suffix('.py'), module / '__init__.py'}:
            raise ValueError(f'Unexpected import path for {name}: {origin}')

    def inventory(root):
        return {p.relative_to(root): hashlib.sha256(p.read_bytes()).digest()
                for pattern in ('*.py', '*.pyi') for p in root.rglob(pattern)}

    expected, actual = inventory(source), inventory(installed)
    changed = sorted(str(p) for p in expected.keys() | actual.keys() if expected.get(p) != actual.get(p))
    if changed:
        raise ValueError(f'Installed Python files differ from this checkout: {changed}')


def verify_metadata(report: Mapping[str, Any], version: str, requirements: Sequence[str],
                    pins: Sequence[str] = ()) -> None:
    """
    Check installed metadata against the source and the intended dependency set.

    :param report: Output of the isolated consumer.
    :type report: dict
    :param version: Version expected from the build revision.
    :type version: str
    :param requirements: Direct runtime requirements with environment markers.
    :type requirements: Sequence[str]
    :param pins: Exact Requests and urllib3 constraints, empty for a normal install.
    :type pins: Sequence[str], optional
    :return: Nothing on success.
    :rtype: None
    :raises ValueError: The identity, runtime requirements or installed versions differ.
    """
    identity = (report['name'], report['version'], report['module_version'], report['requires_python'])
    if identity[:3] != ('pynyaasi', version, version) or SpecifierSet(identity[3] or '') != SpecifierSet('>=3.8'):
        raise ValueError(f'Unexpected package metadata {identity}, expected pynyaasi {version} for Python >=3.8')

    # setup.py places the optional groups behind a single extra marker.
    # Compare all other declarations, including those inactive on this runner.
    extras = {Marker(f'extra == "{name}"') for name in report['extras']}
    actual = Counter(req for req in map(Requirement, report['requires_dist']) if req.marker not in extras)
    expected = Counter(Requirement(line) for line in requirements if line.strip())
    # In particular, pyquery can install lxml transitively even if its declaration disappears.
    direct = Counter(['hbutils', 'requests', 'urllib3', 'pyquery', 'lxml', 'tzlocal'])
    names = Counter(canonicalize_name(req.name) for req in actual.elements()
                    if req.marker is None or req.marker.evaluate({'extra': ''}))
    if names != direct or actual != expected:
        raise ValueError(f'Expected one each of {list(direct)} with {expected}, found {actual}')
    for pin in pins:
        req = Requirement(pin)
        if report[req.name] not in req.specifier:
            raise ValueError(f'Expected {pin}, installed {report[req.name]}')


def urllib3_bounds(python: Tuple[int, int]) -> Tuple[str, Tuple[str, ...]]:
    """
    Select accepted and rejected urllib3 versions independently of the package.

    :param python: Python major and minor version.
    :type python: tuple[int, int]
    :return: Minimum and controls that must fail dependency resolution.
    :rtype: tuple[str, tuple[str, ...]]

    Example::

        >>> urllib3_bounds((3, 12))
        ('1.26.5', ('1.26.0', '1.26.4'))
    """
    if python < (3, 12):
        return '1.26.0', ('1.25.11',)
    return '1.26.5', ('1.26.0', '1.26.4')


def is_project_conflict(code: int, output: str, pin: str, floor: str) -> bool:
    """
    Attribute a rejected pin to the project's effective urllib3 constraint.

    :param code: Exit status of pip.
    :type code: int
    :param output: Combined resolver output.
    :type output: str
    :param pin: Incompatible urllib3 version requested.
    :type pin: str
    :param floor: Expected minimum for this Python.
    :type floor: str
    :return: Whether pip reported the intended conflict.
    :rtype: bool
    """
    return (code == 1 and 'ResolutionImpossible' in output
            and re.search(rf'(?im)^\s*The user requested urllib3=={re.escape(pin)}\s*$', output) is not None
            and re.search(rf'(?im)^\s*pynyaasi \S+ depends on urllib3>={re.escape(floor)}(?=[;\s]|$)', output)
            is not None)


class _Consumer(venv.EnvBuilder):
    def post_setup(self, context):
        self.python = Path(context.env_exe)


def create_environment(target: Path) -> Path:
    """
    Create a consumer with no preinstalled packages, including pip itself.

    :param target: New virtual environment directory.
    :type target: pathlib.Path
    :return: Path of its Python executable.
    :rtype: pathlib.Path
    :raises FileExistsError: The target already exists.
    """
    target.mkdir()
    # Match python -m venv. Copied relocatable interpreters can lose their
    # shared library or standard library when run from the new directory.
    env = _Consumer(symlinks=os.name != 'nt')
    env.create(str(target))
    return env.python


def install_artifact(archive: Path, target: Path, pins: Sequence[str] = ()) -> Path:
    """
    Install one local archive into a new environment owned by the caller.

    Run the controller's pip against the empty environment. Its build and
    verification tools cannot supply undeclared dependencies to the client.

    :param archive: Local wheel or source archive.
    :type archive: pathlib.Path
    :param target: New virtual environment directory.
    :type target: pathlib.Path
    :param pins: Additional exact requirements, empty by default.
    :type pins: Sequence[str], optional
    :return: The new interpreter for downstream checks.
    :rtype: pathlib.Path
    :raises FileExistsError: The target already exists.
    :raises subprocess.CalledProcessError: Installation or dependency checking failed.
    :raises ValueError: The installation report identifies another archive.

    .. code-block:: python

        with TemporaryDirectory() as work:
            python = install_artifact(wheel, Path(work) / 'env')
    """
    archive, target = archive.resolve(), target.absolute()
    python = create_environment(target)
    pip = [*PIP, '--python', str(python)]
    report = target / 'install.json'
    # pip --python re-executes the target without -I. A checkout on
    # PYTHONPATH can otherwise satisfy the install via its .egg-info.
    env = os.environ.copy()
    env.pop('PYTHONPATH', None)
    env.pop('PYTHONHOME', None)
    subprocess.run([*pip, 'install', '--no-cache-dir', '--report', str(report), str(archive), *pins],
                   cwd=target, env=env, check=True)
    verify_download(archive, json.loads(report.read_text(encoding='utf-8')))
    subprocess.run([*pip, 'check'], cwd=target, env=env, check=True)
    return python


# The negative examples keep one misuse per line. Check the location as well as
# the code since an implicit re-export also produces an attr-defined error.
_TYPE_ERRORS = {
    'invalid_result.py': {8: 'assignment', 9: 'attr-defined'},
    'invalid_optional.py': {8: 'operator', 9: 'union-attr', 10: 'union-attr', 11: 'union-attr'},
    'invalid_options.py': dict.fromkeys(range(8, 21), 'arg-type'),
    'invalid_tree.py': dict.fromkeys(range(8, 12), 'assignment'),
    'invalid_time.py': {
        8: 'assignment', 9: 'assignment',
        10: 'Property "datetime_utc" defined in "ListItem" is read-only',
        11: 'Property "datetime_utc" defined in "ResourceItem" is read-only',
    },
}


def verify_type_diagnostics(result: subprocess.CompletedProcess, *, negative: bool) -> None:
    """
    Match each expected diagnostic exactly once, regardless of reporting order.

    The checker uses the same code for unrelated notes and read-only property
    errors. Compare the full message for those cases, including the result type.

    :param result: Completed mypy process with JSON lines on standard output.
    :type result: subprocess.CompletedProcess
    :param negative: Whether the inputs contain the intentional caller mistakes.
    :type negative: bool
    :return: Nothing on success.
    :rtype: None
    :raises ValueError: The checker failed or reported unexpected diagnostics.

    Example::

        >>> ok = subprocess.CompletedProcess(['mypy'], 0, '', '')
        >>> verify_type_diagnostics(ok, negative=False)
    """
    if result.returncode != int(negative) or result.stderr.strip():
        raise ValueError(f'mypy exited {result.returncode}\n{result.stderr}{result.stdout}')

    expected = Counter()
    if negative:
        for file, errors in _TYPE_ERRORS.items():
            for line, code in errors.items():
                expected[file, line, 'error', code] += 1
        for line, name in [(6, 'ListItem'), (7, 'ResourceItem')]:
            expected['invalid_result.py', line, 'note', f'Revealed type is "pynyaasi.client.client.{name}"'] += 1

    actual = Counter()
    for line in result.stdout.strip().splitlines():
        row = json.loads(line)
        diagnostic = row['message'] if row['code'] == 'misc' else row['code']
        actual[row['file'], row['line'], row['severity'], diagnostic] += 1
    if actual != expected:
        raise ValueError(f'Unexpected mypy diagnostics. Missing {expected - actual}, extra {actual - expected}\n'
                         f'{result.stdout}')


def check_consumer_types(python: Path, work: Path) -> None:
    """
    Check external callers against the installed package without running their requests.

    Only the controller needs mypy. Point it at the isolated interpreter and
    keep local packages, custom stubs and cached results out of the check.

    :param python: Interpreter returned by :func:`install_artifact`.
    :type python: pathlib.Path
    :param work: Temporary directory outside the checkout.
    :type work: pathlib.Path
    :return: Nothing on success.
    :rtype: None
    :raises ValueError: An example is empty or the type check failed.
    :raises OSError: A required file or interpreter is unavailable.

    .. code-block:: python

        with TemporaryDirectory() as work:
            python = install_artifact(wheel, Path(work) / 'env')
            check_consumer_types(python, Path(work))
    """
    valid = ('public.py', 'positive.py')
    env = os.environ.copy()
    for name in ('MYPYPATH', 'PYTHONPATH', 'PYTHONHOME'):
        env.pop(name, None)
    with TemporaryDirectory(dir=str(work)) as directory:
        for name in ('mypy.ini', *valid, *_TYPE_ERRORS):
            contents = (ROOT / 'tools/typing_cases' / name).read_bytes()
            if not contents.strip():
                raise ValueError(f'Empty type check input: {name}')
            (Path(directory) / name).write_bytes(contents)
        command = [sys.executable, '-I', '-m', 'mypy', '--config-file', 'mypy.ini', '--strict',
                   '--no-incremental', '--cache-dir', os.devnull, '--output', 'json',
                   '--python-executable', str(python)]
        result = subprocess.run([*command, *valid], cwd=directory, env=env, capture_output=True, text=True)
        verify_type_diagnostics(result, negative=False)
        # The older targets exercise the option sentinel and directory iteration.
        print('mypy: public imports and valid usage passed', flush=True)
        for target in ('3.8', '3.9', '3.12'):
            result = subprocess.run([*command, '--python-version', target, *_TYPE_ERRORS],
                                    cwd=directory, env=env, capture_output=True, text=True)
            verify_type_diagnostics(result, negative=True)
            print(f'mypy target {target}: {sum(map(len, _TYPE_ERRORS.values()))} expected errors, '
                  'ListItem and ResourceItem verified', flush=True)


def _check_rejections(archives, directory, floor, pin):
    args = [*PIP, 'install', '--dry-run', '--ignore-installed', REQUESTS_PIN, f'urllib3=={pin}']
    # First establish the pin is available and compatible with Requests alone.
    subprocess.run(args, cwd=directory, check=True)
    for archive in archives:
        result = subprocess.run([*args, str(archive)], cwd=directory, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        if not is_project_conflict(result.returncode, result.stdout, pin, floor):
            raise RuntimeError(f'{archive.name}: expected a conflict between urllib3=={pin} '
                               f'and pynyaasi requiring urllib3>={floor}\n{result.stdout}')
        print(f'{archive.name}: rejected urllib3=={pin} (requires >={floor})', flush=True)


def _check_install(archive, pins, requirements, check_types):
    print(f'Python {sys.version.split()[0]}: {archive.name} with {pins or "default dependencies"}', flush=True)
    with TemporaryDirectory() as work:
        python = install_artifact(archive, Path(work) / 'env', pins)
        outside = Path(work) / 'consumer'
        outside.mkdir()
        probe = ROOT / 'tools' / 'installed_probe.py'
        report = json.loads(subprocess.check_output([str(python), '-I', str(probe)], cwd=outside))
        verify_metadata(report, VERSION, requirements, pins)
        verify_sources(ROOT / 'pynyaasi', report['origins'])
        if check_types:
            check_consumer_types(python, outside)
        print(f'{archive.name}: {report["version"]}, {len(report["origins"])} modules, '
              f'requests {report["requests"]}, urllib3 {report["urllib3"]}, '
              f'{report["sessions"]}', flush=True)


def _main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist-dir', type=Path, default=Path('dist'))
    parser.add_argument('--check-types', action='store_true', help='Run mypy against each installed distribution.')
    args = parser.parse_args()
    archives = artifacts(args.dist_dir)
    requirements = (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines()
    floor, rejected = urllib3_bounds(sys.version_info[:2])

    failed = []
    for archive in archives:
        try:
            verify_type_marker(archive)
            _check_install(archive, (), requirements, args.check_types)
            _check_install(archive, (REQUESTS_PIN, f'urllib3=={floor}'), requirements, args.check_types)
        except (zipfile.BadZipFile, tarfile.ReadError, subprocess.CalledProcessError, ValueError):
            # Keep the archive, pip, probe or validation error and still check the other format.
            traceback.print_exc()
            failed.append(archive.name)
    if failed:
        raise SystemExit(f'Failed distribution checks: {", ".join(failed)}')

    with TemporaryDirectory() as work:
        for pin in rejected:
            _check_rejections(archives, work, floor, pin)


if __name__ == '__main__':
    _main()
