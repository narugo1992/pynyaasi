"""Check the reports and links that a successful Sphinx exit alone cannot verify."""

import argparse
import re
from importlib import import_module
from pathlib import Path
from urllib.parse import unquote, urlsplit

from lxml import html

from pynyaasi.config.meta import __TITLE__, __VERSION__


def check_tutorials(report, demo):
    """Require actual passes on each tutorial page and current installation output."""
    contents = report.read_text(encoding='utf-8')
    pages, _, summary = contents.partition('Doctest summary')
    if not re.search(r'^\s*[1-9]\d* tests?$', summary, re.MULTILINE):
        raise ValueError(f'{report} has no positive test count in the doctest summary')
    results = {}
    for section in re.split(r'^Document: ', pages, flags=re.MULTILINE)[1:]:
        page, _, body = section.partition('\n')
        results[page] = body
    for name in ('quick_start', 'item_fields', 'network'):
        page = f'tutorials/{name}/index'
        if not re.search(r'^[1-9]\d* passed and 0 failed\.$', results.get(page, ''), re.MULTILINE):
            raise ValueError(f'{report} has no passing examples for {page}')

    lines = demo.read_text(encoding='utf-8').splitlines()
    if lines[:1] != [f'{__TITLE__} {__VERSION__}'] or lines[-2:] != ['NyaaSiClient Session', 'SukebeiClient Session']:
        raise ValueError(f'{demo} should show the current release and both client sessions')


def check_internal_links(directory):
    """Check generated links, including source backlinks created after reference resolution."""
    directory = directory.resolve()
    pages = {path: html.parse(str(path)) for path in directory.rglob('*.html')}
    targets = {path: set(doc.xpath('//*[@id]/@id | //a[@name]/@name')) for path, doc in pages.items()}
    count = 0
    for page, doc in pages.items():
        for href in doc.xpath('//a[@href]/@href'):
            url = urlsplit(href)
            if url.scheme or url.netloc:
                continue
            dest = (page.parent / unquote(url.path)).resolve() if url.path else page
            if dest.is_dir():
                dest = dest / 'index.html'
            if not dest.is_file() or (url.fragment and unquote(url.fragment) not in targets.get(dest, ())):
                raise ValueError(f'Broken link from {page.relative_to(directory).as_posix()} to {href}')
            count += 1
    print(f'Checked {count} local links across {len(pages)} HTML pages')


def check_anchors(directory, path, anchors):
    """Find broken deep links even when the page itself exists."""
    ids = html.parse(str(directory / path)).xpath('//*[@id]/@id')
    missing = sorted(set(anchors).difference(ids))
    if missing:
        raise ValueError(f'Missing HTML anchors in {path} for {missing}')
    print(f'Checked {path}')


def check_api_anchors(directory):
    """Check the documented attributes and each shared or site-specific enum member."""
    check_anchors(directory, 'api_doc/client/client.html', [
        'pynyaasi.client.client.ListItem.is_hidden', 'pynyaasi.client.client.ResourceItem.is_hidden',
    ])
    check_anchors(directory, 'api_doc/client/size.html', ['pynyaasi.client.size.SizeProxy.raw'])
    for package in ('client', 'nyaasi', 'sukebei'):
        module = import_module(f'pynyaasi.{package}.enum')
        enums = ('SortBy', 'Order') if package == 'client' else ('FilterType', 'CategoryType')
        anchors = [f'{module.__name__}.{name}.{member.name}' for name in enums for member in getattr(module, name)]
        check_anchors(directory, f'api_doc/{package}/enum.html', anchors)


def check_client_links(readme, directory):
    """Resolve the two README client links against HTML generated from this checkout."""
    source = readme.read_text(encoding='utf-8')
    for site, name in [('nyaasi', 'NyaaSiClient'), ('sukebei', 'SukebeiClient')]:
        path = f'api_doc/{site}/client.html'
        anchor = f'pynyaasi.{site}.client.{name}'
        url = f'https://pynyaasi.readthedocs.io/en/latest/{path}#{anchor}'
        if f']({url})' not in source:
            raise ValueError(f'{readme} needs a link to {url}')
        check_anchors(directory, path, [anchor])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('builder', choices=['html', 'doctest'])
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.builder == 'html':
        check_client_links(Path('README.md'), args.output)
        check_api_anchors(args.output)
        check_internal_links(args.output)
    else:
        check_tutorials(args.output / 'output.txt', Path('docs/source/tutorials/installation/install_check.demo.py.txt'))
