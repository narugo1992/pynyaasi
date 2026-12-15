def _misuse_results() -> None:
    from pynyaasi.nyaasi import NyaaSiClient
    from pynyaasi.sukebei import SukebeiClient
    a = next(NyaaSiClient().iter_items())
    b = SukebeiClient().get_resource(1)
    reveal_type(a)
    reveal_type(b)
    bad: str = a.id
    b.missing_field
