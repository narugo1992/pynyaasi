from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient


def _misuse_times() -> None:
    row = next(SukebeiClient().iter_items())
    detail = NyaaSiClient().get_resource(1)
    start: str = row.datetime_utc
    end: str = detail.datetime_utc
    row.datetime_utc = detail.datetime_utc
    detail.datetime_utc = row.datetime_utc
