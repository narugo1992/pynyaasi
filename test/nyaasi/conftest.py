import pytest

from pynyaasi.nyaasi import NyaaSiClient


@pytest.fixture()
def client():
    yield NyaaSiClient()
