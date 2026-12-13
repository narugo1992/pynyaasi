"""Protect the Sphinx tutorial check against empty or incomplete runs."""

import pytest

from pynyaasi.config.meta import __TITLE__, __VERSION__
from tools.check_docs import check_client_links, check_internal_links, check_tutorials


@pytest.fixture()
def demo(tmp_path):
    path = tmp_path / 'install_check.demo.py.txt'
    path.write_text(f'{__TITLE__} {__VERSION__}\nNyaaSiClient Session\nSukebeiClient Session\n', encoding='utf-8')
    return path


@pytest.fixture()
def report(tmp_path):
    path = tmp_path / 'output.txt'
    path.write_text(''.join(
        f'Document: tutorials/{page}/index\n-----------\n1 passed and 0 failed.\nTest passed.\n'
        for page in ('quick_start', 'item_fields', 'network')
    ) + '\nDoctest summary\n===============\n    3 tests\n', encoding='utf-8')
    return path


@pytest.mark.unittest
def test_tutorial_report(report, demo):
    check_tutorials(report, demo)
    report.unlink()
    with pytest.raises(FileNotFoundError):
        check_tutorials(report, demo)


@pytest.mark.unittest
@pytest.mark.parametrize('before, after', [
    ('item_fields', 'unrelated'),
    ('1 passed', '0 passed'),
    ('3 tests', '0 tests'),
])
def test_incomplete_tutorial_report(report, demo, before, after):
    report.write_text(report.read_text(encoding='utf-8').replace(before, after, 1), encoding='utf-8')
    with pytest.raises(ValueError, match='tutorials/|summary'):
        check_tutorials(report, demo)


@pytest.mark.unittest
@pytest.mark.parametrize('missing', [__VERSION__, 'NyaaSiClient Session', 'SukebeiClient Session'])
def test_incomplete_installation_output(report, demo, missing):
    demo.write_text(demo.read_text(encoding='utf-8').replace(missing, 'unexpected'), encoding='utf-8')
    with pytest.raises(ValueError, match='install_check'):
        check_tutorials(report, demo)


@pytest.mark.unittest
def test_readme_links_require_real_client_anchors(tmp_path):
    readme = tmp_path / 'README.md'
    links = []
    for site, name in [('nyaasi', 'NyaaSiClient'), ('sukebei', 'SukebeiClient')]:
        page = tmp_path / 'api_doc' / site / 'client.html'
        page.parent.mkdir(parents=True)
        anchor = f'pynyaasi.{site}.client.{name}'
        page.write_text(f'<dt id="{anchor}">{name}</dt>', encoding='utf-8')
        links.append(f'[{name}](https://pynyaasi.readthedocs.io/en/latest/api_doc/{site}/client.html#{anchor})')

    readme.write_text('\n'.join(links), encoding='utf-8')
    check_client_links(readme, tmp_path)
    readme.write_text(links[0], encoding='utf-8')
    with pytest.raises(ValueError, match='SukebeiClient'):
        check_client_links(readme, tmp_path)
    readme.write_text('\n'.join(links), encoding='utf-8')
    (tmp_path / 'api_doc/nyaasi/client.html').write_text('<dt>NyaaSiClient</dt>', encoding='utf-8')
    with pytest.raises(ValueError, match='NyaaSiClient'):
        check_client_links(readme, tmp_path)


@pytest.mark.unittest
def test_source_backlinks_must_reach_the_defining_module(tmp_path):
    api = tmp_path / 'api'
    api.mkdir()
    (api / 'index.html').write_text(
        '<a href="#site.FilterType" id="site.FilterType">Filter</a><a href="https://example.org/">Site</a>',
        encoding='utf-8',
    )
    source = tmp_path / 'source'
    source.mkdir()
    page = source / 'enum.html'
    page.write_text('<a href="../api/#site.FilterType">docs</a>', encoding='utf-8')
    check_internal_links(tmp_path)
    for href in ('../api/index.html#client.FilterType', '../missing.html'):
        page.write_text(f'<a href="{href}">docs</a>', encoding='utf-8')
        with pytest.raises(ValueError, match='source/enum.html'):
            check_internal_links(tmp_path)
