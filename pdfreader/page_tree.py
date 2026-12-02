"""Progressive page-tree traversal shared by document consumers."""

from .types.objects import Page


class PageTreeIndex(object):
    """Discover pages once and reuse the traversal frontier.

    The index retains page objects only after their position in the page tree
    has been discovered. It never reads page contents, resources, annotations,
    or other page attributes.
    """

    def __init__(self, document):
        self.document = document
        self._generation = 0
        self._root = None
        self._catalog_pages_source = None
        self._pages = []
        self._stack = []
        self._node_sources = {}
        self._complete = False
        self._nodes_visited = 0
        self._children_visited = 0
        self._lookups = 0
        self._cache_hits = 0

    def _current_root(self):
        return self.document.root.Pages

    def _reset(self, root=None):
        self._root = self._current_root() if root is None else root
        self._catalog_pages_source = dict.__getitem__(
            self.document.root, "Pages"
        )
        self._pages = []
        self._stack = [[self._root, 0]]
        self._node_sources = {}
        self._remember_node(self._root)
        self._complete = False
        self._nodes_visited = 1
        self._children_visited = 0
        self._lookups = 0
        self._cache_hits = 0

    def _ensure_current_root(self):
        if self._root is None:
            self._reset()
            return
        root = self._current_root()
        if root is not self._root:
            self._generation += 1
            self._reset(root)

    def _remember_node(self, node):
        raw_kids = dict.__getitem__(node, "Kids")
        kids = node.Kids
        self._node_sources[id(node)] = (node, raw_kids, kids)
        return kids

    def _clear_replaced_structure_caches(self):
        catalog = self.document.root
        if self._root is None:
            cached_root = catalog._cache.pop("Pages", None)
            if cached_root is not None:
                cached_root._cache.pop("Kids", None)
            return
        raw_pages = dict.__getitem__(catalog, "Pages")
        if raw_pages is not self._catalog_pages_source:
            catalog._cache.pop("Pages", None)

        for node, raw_kids, unused_kids in self._node_sources.values():
            if dict.__getitem__(node, "Kids") is not raw_kids:
                node._cache.pop("Kids", None)

    def invalidate(self):
        """Discard all discovered positions after a page-tree mutation."""
        self._clear_replaced_structure_caches()
        self._generation += 1
        if self._root is not None:
            self._reset()

    def _discover_next(self):
        while self._stack:
            node, child_index = self._stack[-1]
            kids = self._node_sources[id(node)][2]
            if child_index >= len(kids):
                self._stack.pop()
                continue

            self._stack[-1][1] += 1
            child = kids[child_index]
            self._children_visited += 1
            if isinstance(child, Page):
                self._pages.append(child)
                return child

            self._nodes_visited += 1
            self._remember_node(child)
            self._stack.append([child, 0])

        self._complete = True
        raise IndexError("page does not exist")

    def page(self, number):
        """Return the one-based page *number*, discovering only as needed."""
        if number < 1:
            raise IndexError(number)
        self._ensure_current_root()
        self._lookups += 1

        index = number - 1
        if index < len(self._pages):
            self._cache_hits += 1
            return self._pages[index]

        if self._complete:
            raise IndexError(number)

        while len(self._pages) <= index:
            try:
                self._discover_next()
            except IndexError:
                raise IndexError(number)
        return self._pages[index]

    def pages(self):
        """Yield pages in order while extending this shared index lazily."""
        number = 1
        while True:
            try:
                yield self.page(number)
            except IndexError:
                return
            number += 1

    def statistics(self):
        """Return compact counters used by diagnostics and benchmarks."""
        return {
            "cache_hits": self._cache_hits,
            "children_visited": self._children_visited,
            "complete": self._complete,
            "discovered_pages": len(self._pages),
            "generation": self._generation,
            "lookups": self._lookups,
            "nodes_visited": self._nodes_visited,
            "pending_depth": len(self._stack),
        }
