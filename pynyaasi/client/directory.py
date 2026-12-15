"""Browse a resource's file list as a tree of directories and files.

Every node presents a sequence of its immediate children. File sizes come from
the labels displayed by the site, so totals are estimates.
"""

import collections.abc
import sys
from operator import itemgetter
from typing import TYPE_CHECKING, List, Sequence, Union, overload

from hbutils.scale import size_to_bytes_str
from hbutils.string import format_tree

from .size import SizeProxy, _text_to_bytes


# On Python 3.8 typing.Sequence adds Generic.__new__ and hides all three
# constructor signatures. The original ABC supports type arguments from 3.9.
if TYPE_CHECKING or sys.version_info >= (3, 9):
    _Children = collections.abc.Sequence['DirectoryTreeNode']
else:
    _Children = collections.abc.Sequence


class DirectoryTreeNode(_Children):
    """
    Inspect a file or directory and iterate over its direct children.

    Use :class:`Directory` or :class:`File` to build a tree. Each node is a
    sequence, so an empty folder and a single file both evaluate to false.
    Test ``tree is not None`` to distinguish a present root from a missing list.

    :param name: The node's display name, including internal spaces.
    :type name: str
    :param is_folder: Whether this node represents a directory.
    :type is_folder: bool

    Example::

        >>> from pynyaasi.client import Directory, File
        >>> root = Directory('demo', [File('readme.txt', '1 Byte')])
        >>> len(root), root[0].name, root[0].size.raw
        (1, 'readme.txt', '1 Byte')
        >>> [child.name for child in root]
        ['readme.txt']
        >>> root[:] == [root[0]]
        True
        >>> root.is_folder, root[0].is_folder, len(root[0])
        (True, False, 0)
    """

    def __init__(self, name: str, is_folder: bool) -> None:
        """Store the name and node kind for the concrete tree implementation."""
        self._name = name
        self._is_folder = is_folder

    @property
    def name(self) -> str:
        """
        Read the node name without its size or display icon.

        :return: The name supplied to the constructor.
        :rtype: str
        """
        return self._name

    @property
    def is_folder(self) -> bool:
        """
        Distinguish a directory, including an empty one, from a file.

        :return: True for a directory and false for a file.
        :rtype: bool
        """
        return self._is_folder

    @overload
    def __getitem__(self, index: int) -> 'DirectoryTreeNode':
        """
        Select one immediate child.

        :param index: Position counted from the start or, if negative, the end.
        :type index: int
        :return: The child at that position.
        :rtype: DirectoryTreeNode
        """

    @overload
    def __getitem__(self, index: slice) -> List['DirectoryTreeNode']:
        """
        Copy a range of immediate children.

        :param index: Slice of positions to include.
        :type index: slice
        :return: A new list that shares the selected children.
        :rtype: list[DirectoryTreeNode]
        """

    def __getitem__(self, index: Union[int, slice]) -> Union['DirectoryTreeNode', List['DirectoryTreeNode']]:
        """
        Select an immediate child or slice of children in display order.

        :param index: A zero-based position, negative index or slice.
        :type index: int or slice
        :return: One child for an index or a list of children for a slice.
        :rtype: DirectoryTreeNode or list[DirectoryTreeNode]
        :raises IndexError: If an integer index is out of range.
        :raises TypeError: If the index or slice components are invalid.
        :raises ValueError: If the slice step is zero.
        :raises NotImplementedError: If the subclass does not supply children.
        """
        return self._list_children()[index]

    def __len__(self) -> int:
        """
        Count the immediate children, excluding descendants of child directories.

        :return: The number of children, always zero for a file.
        :rtype: int
        :raises NotImplementedError: If the subclass does not supply children.
        """
        return len(self._list_children())

    def _size_raw(self) -> str:
        """
        Get the raw size of the node.

        :raise: NotImplementedError

        :return: The raw size of the node.
        :rtype: str
        """
        raise NotImplementedError  # pragma: no cover

    def _bytes_count(self) -> int:
        """
        Get the byte count of the node's size.

        :raise: NotImplementedError

        :return: The byte count of the node's size.
        :rtype: int
        """
        raise NotImplementedError  # pragma: no cover

    @property
    def size(self) -> SizeProxy:
        """
        Read a file's display size or the formatted estimate for a directory.

        :return: A new proxy for the current size label.
        :rtype: pynyaasi.client.size.SizeProxy
        :raises ValueError: If a descendant's size cannot be parsed for the total.
        :raises NotImplementedError: If the subclass does not supply a size.
        """
        return SizeProxy(self._size_raw())

    def _list_children(self) -> List['DirectoryTreeNode']:
        """
        Get a list of children nodes.

        :raise: NotImplementedError

        :return: A list of children nodes.
        :rtype: List[DirectoryTreeNode]
        """
        raise NotImplementedError  # pragma: no cover

    def _title(self):
        return f'{self._name} [{"file" if not self._is_folder else "folder"}, {self._size_raw()}]'

    def _node_info(self):
        return self._title(), [child._node_info() for child in self._list_children()]

    def __str__(self):
        """
        Render the subtree with names, node kinds and display sizes.

        :return: A multiline tree rooted at this node.
        :rtype: str
        :raises ValueError: If a descendant's size cannot be parsed for a total.
        :raises NotImplementedError: If the subclass lacks a size or children.
        """
        return format_tree(self._node_info(), format_node=itemgetter(0), get_children=itemgetter(1))

    def __repr__(self):
        """
        Summarise this node without listing its children.

        :return: The class, name, kind and display size.
        :rtype: str
        :raises ValueError: If a descendant's size cannot be parsed for the total.
        :raises NotImplementedError: If the subclass does not supply a size.
        """
        return f'<{self.__class__.__name__} {self._title()}>'

    def _info(self):
        raise NotImplementedError  # pragma: no cover

    def __eq__(self, other):
        """
        Compare nodes of the same concrete type by their stored values.

        File equality includes the original size text. Directory equality
        includes the order and contents of the child nodes.

        :param other: The object to compare with this node.
        :type other: object
        :return: Whether both nodes have the same kind, name and contents.
        :rtype: bool
        :raises NotImplementedError: If the subclass does not define its comparison data.
        """
        if self is other:
            return True
        elif type(other) == type(self):
            return self._info() == other._info()
        else:
            return False

    def __hash__(self):
        """
        Hash the same node data that determines equality.

        A directory hashes its children in the order captured at construction.

        :return: A hash of the name and the stored file size or child sequence.
        :rtype: int
        :raises TypeError: If any component is unhashable.
        :raises NotImplementedError: If the subclass does not define its comparison data.
        """
        return hash(self._info())


class Directory(DirectoryTreeNode):
    """
    Group files and subdirectories in the order shown on the site.

    The directory copies the sequence and shares the child nodes. Editing the
    original list later leaves the directory's contents, size and hash unchanged.

    The size estimate sums the byte values of all descendant file labels
    before formatting the total. Moving files into subdirectories leaves
    this estimate unchanged. ``folder.size.bytes`` converts the formatted
    total back to bytes, so it can differ from the sum of the file sizes.

    :param name: The directory's display name.
    :type name: str
    :param children: The directory's immediate children, in order.
    :type children: Sequence[DirectoryTreeNode]

    Example::

        >>> from pynyaasi.client import Directory, File
        >>> files = [File('readme.txt', '1 Byte')]
        >>> folder = Directory('demo', files)
        >>> cache = {folder: 'saved'}
        >>> files.clear()
        >>> cache[folder]
        'saved'
        >>> len(folder), folder[0].name, folder[0].size.raw
        (1, 'readme.txt', '1 Byte')
        >>> folder.size.bytes
        1
    """

    def __init__(self, name: str, children: Sequence[DirectoryTreeNode]) -> None:
        """Take a shallow copy of the children in display order."""
        DirectoryTreeNode.__init__(self, name, is_folder=True)
        self._children = list(children)

    def _size_raw(self) -> str:
        """
        Get the raw size of the directory.

        :return: The raw size of the directory.
        :rtype: str
        """
        return size_to_bytes_str(self._bytes_count(), precision=1)

    def _bytes_count(self) -> int:
        """
        Get the byte count of the directory's size.

        :return: The byte count of the directory's size.
        :rtype: int
        """
        return sum([child._bytes_count() for child in self._children])

    def _list_children(self) -> List['DirectoryTreeNode']:
        """
        Get a list of child nodes.

        :return: A list of child nodes.
        :rtype: List[DirectoryTreeNode]
        """
        return self._children

    def _info(self):
        return self.name, tuple(self._children)


class File(DirectoryTreeNode):
    """
    Represent a single file, either at the root or inside a directory.

    Read the original label as ``file.size.raw``. Accessing ``file.size.bytes``
    parses the label on demand. A file has no children.

    :param name: The file name without the displayed size.
    :type name: str
    :param size_raw: The displayed number and unit, for example ``1.5 KiB``.
    :type size_raw: str

    Example::

        >>> from pynyaasi.client import File
        >>> file = File('notes.txt', '1.5 KiB')
        >>> file.size.raw, int(file.size)
        ('1.5 KiB', 1536)
        >>> file is not None, bool(file), file[:]
        (True, False, [])
        >>> file == File('notes.txt', '1536 Bytes')
        False
    """

    def __init__(self, name: str, size_raw: str) -> None:
        """Keep the displayed size text so its precision survives a round trip."""
        DirectoryTreeNode.__init__(self, name, is_folder=False)
        self._size_raw_text = size_raw

    def _size_raw(self) -> str:
        """
        Get the raw size of the file.

        :return: The raw size of the file.
        :rtype: str
        """
        return self._size_raw_text

    def _bytes_count(self) -> int:
        """
        Get the byte count of the file's size.

        :return: The byte count of the file's size.
        :rtype: int
        """
        return _text_to_bytes(self._size_raw_text)

    def _list_children(self) -> List['DirectoryTreeNode']:
        """
        Get a list of child nodes (empty for files).

        :return: An empty list.
        :rtype: List[DirectoryTreeNode]
        """
        return []

    def _info(self):
        return self.name, self._size_raw_text
