import pytest

from pynyaasi.sukebei import SukebeiClient


@pytest.fixture()
def client():
    yield SukebeiClient()
