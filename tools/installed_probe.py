"""Exercise both clients with only the dependencies installed by the distribution.

Run this file by absolute path with the consumer's isolated interpreter. Keeping
the probe independent of the build tools exposes missing runtime dependencies.
"""

import json
import sys
import sysconfig
from importlib import metadata
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence


def verify_origins(paths: Mapping[str, Path], roots: Sequence[Path]) -> None:
    """
    Reject imports outside the consumer's installation directories.

    A path file in site-packages can still expose the checkout under
    ``python -I``. Check every loaded module, including nested packages.

    :param paths: Imported module names and their files.
    :type paths: Mapping[str, pathlib.Path]
    :param roots: Allowed installation directories.
    :type roots: Sequence[pathlib.Path]
    :return: Nothing on success.
    :rtype: None
    :raises ValueError: A module resolved outside the installation.

    Example::

        >>> site = Path('venv/site-packages')
        >>> verify_origins({'pynyaasi': site / 'pynyaasi/__init__.py'}, [site])
    """
    allowed = {root.resolve() for root in roots}
    for name, path in paths.items():
        if allowed.isdisjoint(path.resolve().parents):
            raise ValueError(f'{name} came from outside the installation: {path.resolve()}')


def inspect_install() -> Dict[str, Any]:
    """
    Load the public clients and collect the installed distribution's metadata.

    Accessing the lazy session exercises the HTTP backend without making a request.

    :return: JSON-compatible import paths, typing marker, session types, versions and requirements.
    :rtype: dict
    :raises ImportError: A client or runtime dependency is missing.
    :raises TypeError: A default backend failed to provide a Requests session.
    :raises ValueError: A module or its metadata came from another installation, or the typing marker is invalid.

    Example for a clean installation::

        >>> inspect_install()['sessions']
        ['Session', 'Session']
    """
    import requests

    from pynyaasi.config.meta import __VERSION__
    from pynyaasi.nyaasi import NyaaSiClient
    from pynyaasi.sukebei import SukebeiClient

    sessions = []
    for client in (NyaaSiClient(), SukebeiClient()):
        session = client.session
        if not isinstance(session, requests.Session):
            raise TypeError(f'{type(client).__name__}.session must be a requests.Session')
        sessions.append(type(session).__name__)

    paths = {name: Path(module.__file__) for name, module in sys.modules.items()
             if name == 'pynyaasi' or name.startswith('pynyaasi.')}
    verify_origins(paths, [Path(sys.prefix)])
    verify_origins(paths, [Path(sysconfig.get_path(key)) for key in ('purelib', 'platlib')])
    dist = metadata.distribution('pynyaasi')
    # An earlier sys.path entry can provide only .dist-info and no code.
    location = dist.locate_file('pynyaasi/__init__.py').resolve()
    if location != paths['pynyaasi'].resolve():
        raise ValueError(f'pynyaasi metadata came from {location.parent.parent}, imported {paths["pynyaasi"]}')
    marker = location.with_name('py.typed')
    recorded = [entry.as_posix() for entry in dist.files or () if entry.name == 'py.typed']
    if (recorded != ['pynyaasi/py.typed'] or marker.is_symlink() or not marker.is_file()
            or marker.stat().st_size != 0):
        raise ValueError(f'Expected one empty installed file at {marker}, recorded {recorded}')
    return {
        'type_marker': str(marker),
        'name': dist.metadata['Name'], 'version': dist.version, 'module_version': __VERSION__,
        'requires_python': dist.metadata['Requires-Python'], 'requires_dist': dist.requires,
        'extras': dist.metadata.get_all('Provides-Extra', []),
        'requests': metadata.version('requests'), 'urllib3': metadata.version('urllib3'),
        'sessions': sessions, 'origins': {name: str(path.resolve()) for name, path in paths.items()},
    }


_blocked = []


def _offline(event, args):
    if event in {'socket.connect', 'socket.sendto', 'socket.sendmsg', 'socket.getaddrinfo',
                 'socket.getnameinfo', 'socket.gethostbyname', 'socket.gethostbyaddr'}:
        # SystemExit in a worker thread stops only that thread. Preserve the
        # attempt for the main thread even if initialization returns normally.
        _blocked.append(f'Unexpected network access during client initialization: {event}')
        raise SystemExit(_blocked[-1])


if __name__ == '__main__':
    _offline.__cantrace__ = True
    sys.addaudithook(_offline)
    report = inspect_install()
    if _blocked:
        raise SystemExit(_blocked[0])
    print(json.dumps(report))
