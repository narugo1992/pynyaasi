"""Search sukebei.nyaa.si with its own client, categories and filters.

Import the client and its search options together. Codes shared by the two
sites can have different meanings.
"""

from .client import SukebeiClient
from .enum import SUKEBEI_ENDPOINT, FilterType, CategoryType
