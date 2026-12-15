"""Search nyaa.si with its own client, categories and filters.

Import the client and its search options together. Codes shared by the two
sites can have different meanings.
"""

from .client import NyaaSiClient as NyaaSiClient
from .enum import NYAASI_ENDPOINT as NYAASI_ENDPOINT, CategoryType as CategoryType, FilterType as FilterType
