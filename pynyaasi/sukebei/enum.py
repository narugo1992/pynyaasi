"""Select filters and categories for https://sukebei.nyaa.si."""

from enum import Enum, unique

#: Base URL for listings and resource lookups on this site.
SUKEBEI_ENDPOINT = 'https://sukebei.nyaa.si'


@unique
class FilterType(str, Enum):
    """
    Restrict listings on https://sukebei.nyaa.si by the site's quality flags.

    Pass a member as ``filter`` when searching. The default includes
    remakes and uploads from users without trusted status.

    Example::

        >>> from pynyaasi.sukebei import FilterType
        >>> FilterType.TRUSTED_ONLY.value
        '2'
    """
    #: No filter.
    NO_FILTER = '0'
    #: No remakes.
    NO_REMAKES = '1'
    #: Trusted only.
    TRUSTED_ONLY = '2'


@unique
class CategoryType(str, Enum):
    """
    Select a category or subcategory on https://sukebei.nyaa.si.

    Pass a member as ``category`` when searching. The two sites can use
    the same code for different categories, so use the client's own enum.

    Example::

        >>> from pynyaasi.sukebei import CategoryType
        >>> CategoryType.ALL_CATEGORIES.value
        '0_0'
    """
    #: All categories.
    ALL_CATEGORIES = '0_0'
    #: Art.
    ART = '1_0'
    #: Art - Anime.
    ART_ANIME = '1_1'
    #: Art - Doujinshi.
    ART_DOUJINSHI = '1_2'
    #: Art - Games.
    ART_GAMES = '1_3'
    #: Art - Manga.
    ART_MANGA = '1_4'
    #: Art - Pictures.
    ART_PICTURES = '1_5'
    #: Real Life.
    REAL_LIFE = '2_0'
    #: Real Life - Pictures.
    REAL_LIFE_PICTURES = '2_1'
    #: Real Life - Videos.
    REAL_LIFE_VIDEOS = '2_2'
