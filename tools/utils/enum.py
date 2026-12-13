"""Generate the documented enum modules from the two sites' search menus."""

import re


def _write_members(stream, options):
    for title, value in options:
        name = re.sub(r'[\W_]+', '_', title).strip('_').upper()
        label = ' '.join(title.split())
        print(f'    #: {label}.', file=stream)
        print(f'    {name} = {value!r}', file=stream)


def write_site_enums(output_file, site, endpoint, filters, categories):
    """
    Write the endpoint, filters and categories in the site's display order.

    Both sync commands use the same template so their examples survive regeneration.

    :param output_file: Destination Python module.
    :type output_file: str
    :param site: Importable site subpackage.
    :type site: str
    :param endpoint: Base URL for this client.
    :type endpoint: str
    :param filters: Pairs of labels and codes from the filter menu.
    :type filters: list[tuple[str, str]]
    :param categories: Pairs of labels and codes from the category menu.
    :type categories: list[tuple[str, str]]
    :return: None.
    :rtype: None
    :raises OSError: If the destination cannot be written.
    """
    with open(output_file, 'w', encoding='utf-8') as stream:
        print(f'''"""Select filters and categories for {endpoint}."""

from enum import Enum, unique

#: Base URL for listings and resource lookups on this site.
{site.upper()}_ENDPOINT = {endpoint!r}


@unique
class FilterType(str, Enum):
    """
    Restrict listings on {endpoint} by the site's quality flags.

    Pass a member as ``filter`` when searching. The default includes
    remakes and uploads from users without trusted status.

    Example::

        >>> from pynyaasi.{site} import FilterType
        >>> FilterType.TRUSTED_ONLY.value
        '2'
    """''', file=stream)
        _write_members(stream, filters)
        print(f'''

@unique
class CategoryType(str, Enum):
    """
    Select a category or subcategory on {endpoint}.

    Pass a member as ``category`` when searching. The two sites can use
    the same code for different categories, so use the client's own enum.

    Example::

        >>> from pynyaasi.{site} import CategoryType
        >>> CategoryType.ALL_CATEGORIES.value
        '0_0'
    """''', file=stream)
        _write_members(stream, categories)
