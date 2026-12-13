import os.path
from functools import partial

import click

from .enum import get_f_list, get_c_list, WEBSITE_ROOT
from ..utils import GLOBAL_CONTEXT_SETTINGS
from ..utils import print_version as _origin_print_version
from ..utils.enum import write_site_enums

print_version = partial(_origin_print_version, 'tools.sukebei')


@click.group(context_settings={**GLOBAL_CONTEXT_SETTINGS}, help=f'Command-Line Tools for {WEBSITE_ROOT}')
@click.option('-v', '--version', is_flag=True,
              callback=print_version, expose_value=False, is_eager=True)
def cli():
    pass  # pragma: no cover


@cli.command('sync', context_settings={**GLOBAL_CONTEXT_SETTINGS},
             help=f'Sync enums for {WEBSITE_ROOT}')
@click.option('-o', '--output_file', 'output_file', type=str,
              default=os.path.join('pynyaasi', 'sukebei', 'enum.py'),
              help='Write the site enums to this Python file.', show_default=True)
def sync(output_file):
    write_site_enums(output_file, 'sukebei', WEBSITE_ROOT, get_f_list(), get_c_list())


if __name__ == '__main__':
    cli()
