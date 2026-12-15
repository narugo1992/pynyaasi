from typing import Sequence

from pynyaasi.client import DirectoryTreeNode


def _misuse_children(tree: DirectoryTreeNode) -> None:
    # Keep these examples usable with a Python 3.8 target.
    title: str = next(iter(tree))
    filename: str = tree[0]
    single: DirectoryTreeNode = tree[:]
    many: Sequence[str] = tree
