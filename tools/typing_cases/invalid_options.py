from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient


def _invalid_arguments() -> None:
    n = NyaaSiClient()
    s = SukebeiClient()
    n.iter_items(category=20)
    n.iter_items(filter=20)
    n.iter_items(sort_by=20)
    n.iter_items(order=20)
    s.iter_items_by_page(category=20)
    s.iter_items_by_page(filter=20)
    s.iter_items_by_page(sort_by=20)
    s.iter_items_by_page(order=20)
    n.get_resource('1')
    s.iter_items_by_page(page='1')
    n.iter_items(from_page='1')
    NyaaSiClient(timeout='30')
    SukebeiClient(timeout=(1,))
