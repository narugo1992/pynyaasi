Installation
===================

Install the latest release from PyPI with Python 3.8 or later.

.. code:: shell

    python -m pip install pynyaasi

To try the development version from GitHub, run the following command.

.. code:: shell

    python -m pip install -U git+https://github.com/narugo1992/pynyaasi.git@main

HTTP dependencies
-----------------

Let pip select compatible releases of Requests and urllib3. Starting with
``pynyaasi`` 0.2.1, pip checks the following urllib3 minimums at install time.

.. list-table::
    :header-rows: 1

    * - Python
      - Minimum urllib3
      - Reason
    * - 3.8–3.11
      - 1.26.0
      - The default session uses the ``allowed_methods`` argument of ``Retry``.
    * - 3.12 and later
      - 1.26.5
      - Earlier 1.26 releases can fail to import ``urllib3.packages.six.moves``.

Requests 2.20–2.24 require urllib3 below 1.26. Requests 2.25 is the
first compatible release for urllib3 1.26, and Requests 2.30 adds support
for urllib3 2.x. Prefer a current compatible release over pinning a minimum.

Check the installation
----------------------

Run this example outside the source tree. Accessing ``client.session`` creates
the default session on first use, without sending a request to either site.

.. literalinclude:: install_check.demo.py
    :language: python
    :linenos:

.. literalinclude:: install_check.demo.py.txt
    :language: text
    :linenos:

To check a local checkout in a fresh environment, run these commands from the
repository root in a POSIX shell. Replace ``.`` in the install command with
the path to a wheel or source archive to check a built distribution.

.. code-block:: shell

    workdir=$(mktemp -d)
    python -m venv "$workdir/venv"
    py="$workdir/venv/bin/python"
    "$py" -m pip install .
    "$py" -m pip check
    "$py" -I docs/source/tutorials/installation/install_check.demo.py

The ``-I`` option excludes the working directory and ignores ``PYTHONPATH``.
Check the version and the two ``Session`` lines in the output.

Verify a local build
--------------------

To reproduce the Release Test for one Python version, activate a fresh
virtual environment and run these commands in a POSIX shell at the repository
root. Use a new output directory so an older build cannot enter the check.

.. code-block:: shell

    python -m pip install --upgrade 'pip>=23' 'packaging>=23' build twine
    packages=$(mktemp -d)
    make package DIST_DIR="$packages"
    python -m twine check --strict "$packages"/*
    make check_dist DIST_DIR="$packages"

If you already have the wheel and source archive in ``dist/``, run
``make check_dist`` to test that pair without rebuilding it. Use the same
checkout that produced the files. Several commits can share a version
number, so the check compares the installed Python files with the checkout.

The check downloads dependencies from the package index. It installs each
archive twice, first with pip's default choices and then with Requests
2.31.0 and the minimum urllib3 for this Python. The fixed versions are
compatibility tests. Keep the default choices for everyday use.

Each installation gets an empty virtual environment. The check runs
``pip check``, verifies the metadata and import paths, and creates both
clients' default sessions outside the checkout with network access blocked.
It also checks that pip rejects older urllib3 versions because of the
package's requirement. A failed download is an error in either case.

.. _installed-types:

Check types in an installed package
------------------------------------

Starting with 0.3.0, both archives include ``pynyaasi/py.typed``. This marker
tells type checkers to read the annotations in the installed package. You can
use the :ref:`public imports and result types <typed-results>` without installing
separate stubs. Running the clients does not require a type checker.

``make check_dist`` checks the marker in each archive and in each installed copy.
To repeat the additional type checks from Release Test, use the Python 3.12
environment and the same ``packages`` directory from the previous example.

.. code-block:: shell

    python -m pip install -r tools/typing_cases/requirements.txt
    make check_dist DIST_DIR="$packages" CHECK_TYPES=1

This installs mypy 1.16.1 in the verification environment. The four client
installations stay separate. For each one, mypy checks the public imports and
valid usage in strict mode outside the checkout. It also checks the locations
and error codes of deliberate mistakes targeting Python 3.8, 3.9 and 3.12.
The examples never send requests. The runtime installation checks still run
on every supported Python version from 3.8 through 3.14.
