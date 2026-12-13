"""Select filters and categories for https://nyaa.si."""

from enum import Enum, unique

#: Base URL for listings and resource lookups on this site.
NYAASI_ENDPOINT = 'https://nyaa.si'


@unique
class FilterType(str, Enum):
    """
    Restrict listings on https://nyaa.si by the site's quality flags.

    Pass a member as ``filter`` when searching. The default includes
    remakes and uploads from users without trusted status.

    Example::

        >>> from pynyaasi.nyaasi import FilterType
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
    Select a category or subcategory on https://nyaa.si.

    Pass a member as ``category`` when searching. The two sites can use
    the same code for different categories, so use the client's own enum.

    Example::

        >>> from pynyaasi.nyaasi import CategoryType
        >>> CategoryType.ALL_CATEGORIES.value
        '0_0'
    """
    #: All categories.
    ALL_CATEGORIES = '0_0'
    #: Anime.
    ANIME = '1_0'
    #: Anime - AMV.
    ANIME_AMV = '1_1'
    #: Anime - English.
    ANIME_ENGLISH = '1_2'
    #: Anime - Non-English.
    ANIME_NON_ENGLISH = '1_3'
    #: Anime - Raw.
    ANIME_RAW = '1_4'
    #: Audio.
    AUDIO = '2_0'
    #: Audio - Lossless.
    AUDIO_LOSSLESS = '2_1'
    #: Audio - Lossy.
    AUDIO_LOSSY = '2_2'
    #: Literature.
    LITERATURE = '3_0'
    #: Literature - English.
    LITERATURE_ENGLISH = '3_1'
    #: Literature - Non-English.
    LITERATURE_NON_ENGLISH = '3_2'
    #: Literature - Raw.
    LITERATURE_RAW = '3_3'
    #: Live Action.
    LIVE_ACTION = '4_0'
    #: Live Action - English.
    LIVE_ACTION_ENGLISH = '4_1'
    #: Live Action - Idol/PV.
    LIVE_ACTION_IDOL_PV = '4_2'
    #: Live Action - Non-English.
    LIVE_ACTION_NON_ENGLISH = '4_3'
    #: Live Action - Raw.
    LIVE_ACTION_RAW = '4_4'
    #: Pictures.
    PICTURES = '5_0'
    #: Pictures - Graphics.
    PICTURES_GRAPHICS = '5_1'
    #: Pictures - Photos.
    PICTURES_PHOTOS = '5_2'
    #: Software.
    SOFTWARE = '6_0'
    #: Software - Apps.
    SOFTWARE_APPS = '6_1'
    #: Software - Games.
    SOFTWARE_GAMES = '6_2'
