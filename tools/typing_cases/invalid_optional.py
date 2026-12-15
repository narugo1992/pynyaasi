from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient


def _unguarded() -> None:
    row = next(NyaaSiClient().iter_items())
    detail = SukebeiClient().get_resource(1)
    count = row.seeders + 1
    category = detail.category.name
    filename = detail.directory_tree.name
    info = detail.information.upper()
