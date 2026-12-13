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

The ``-I`` option keeps the checkout and ``PYTHONPATH`` off the import path.
Check the version and the two ``Session`` lines in the output.
