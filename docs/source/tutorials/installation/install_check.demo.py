from pynyaasi.config.meta import __TITLE__, __VERSION__, __AUTHOR__, __DESCRIPTION__
from pynyaasi.nyaasi import NyaaSiClient
from pynyaasi.sukebei import SukebeiClient

if __name__ == '__main__':
    print(__TITLE__, __VERSION__)
    print(__DESCRIPTION__)
    print('Powered by', __AUTHOR__)
    for client in (NyaaSiClient(), SukebeiClient()):
        print(type(client).__name__, type(client.session).__name__)
