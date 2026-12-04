"""Progressive page-tree traversal shared by document consumers."""

from .exceptions import ParserException
from .types.native import IndirectReference
from .types.objects import Page, PageTreeNode


class PageTreeIndex(object):
    """Discover pages once and reuse the traversal frontier.

    The index retains page objects only after their position in the page tree
    has been discovered. It never reads page contents, resources, annotations,
    or other page attributes.
    """

    def __init__(self, document):
        self.document = document
        limits = getattr(document, 'cache_limits', None)
        self._bounded_pages = limits is not None and limits.pages is not None
        self._generation = 0
        self._root = None
        self._root_source = None
        self._root_identity = None
        self._pages = []
        self._page_sources = []
        self._stack = []
        self._frontier = None
        self._seen_nodes = set()
        self._complete = False
        self._nodes_visited = 0
        self._children_visited = 0
        self._lookups = 0
        self._cache_hits = 0

    @staticmethod
    def _source_identity(source):
        if isinstance(source, IndirectReference):
            return 'reference', source.num, source.gen
        return 'direct', id(source)

    @staticmethod
    def _compact_source(source, resolved):
        if isinstance(source, IndirectReference):
            return source
        reference = getattr(resolved, '_array_source_reference', None)
        return reference if reference is not None else source

    def _current_root_source(self):
        if not self._bounded_pages:
            self.document.root.Pages
        try:
            return dict.__getitem__(self.document.root, 'Pages')
        except (KeyError, TypeError):
            return self.document.root.Pages

    def _node_frame(self, source, node, child_index=0):
        return [source, node, node.Kids, child_index]

    def _build_source(self, source):
        if self._bounded_pages and isinstance(source, IndirectReference):
            return self.document._page_tree_obj_by_ref(source)
        return self.document.build(source, lazy=True)

    def _build_root(self, source):
        if isinstance(source, IndirectReference):
            return self._build_source(source)
        return self.document.root.Pages

    def _reset(self, root_source=None):
        if root_source is None:
            root_source = self._current_root_source()
        self._root_source = root_source
        self._root_identity = self._source_identity(root_source)
        self._root = self._build_root(root_source)
        self._pages = []
        self._page_sources = []
        self._stack = [self._node_frame(root_source, self._root)]
        self._frontier = None
        self._seen_nodes = {self._root_identity}
        self._complete = False
        self._nodes_visited = 1
        self._children_visited = 0
        self._lookups = 0
        self._cache_hits = 0

    def _ensure_current_root(self):
        root_source = self._current_root_source()
        root_identity = self._source_identity(root_source)
        if self._root_source is None:
            self._reset(root_source)
            return
        if root_identity != self._root_identity:
            self._generation += 1
            self._reset(root_source)

    def _restore_frontier(self):
        if self._stack or self._frontier is None:
            return
        self._stack = []
        for position, (source, child_index) in enumerate(self._frontier):
            node = self._build_root(source) if position == 0 \
                else self._build_source(source)
            self._stack.append(self._node_frame(source, node, child_index))
        self._root = self._stack[0][1] if self._stack else None
        self._frontier = None

    def clear_cache(self):
        """Release page and node wrappers without losing discovered positions."""
        if self._stack:
            self._frontier = [
                (source, child_index)
                for source, unused_node, unused_kids, child_index in self._stack
            ]
        self._stack = []
        self._root = None
        self._pages = list(self._page_sources)

    def restore(self, page_sources):
        """Restore a fully discovered list of indirect page locations."""
        self._root_source = self._current_root_source()
        self._root_identity = self._source_identity(self._root_source)
        self._root = None
        self._pages = list(page_sources)
        self._page_sources = list(page_sources)
        self._stack = []
        self._frontier = None
        self._seen_nodes = set()
        self._complete = True
        self._nodes_visited = 0
        self._children_visited = 0
        self._lookups = 0
        self._cache_hits = 0

    def invalidate(self):
        """Discard all discovered positions after a page-tree mutation."""
        self._generation += 1
        if self._root_source is not None:
            self._reset()

    def _discover_next(self):
        self._restore_frontier()
        while self._stack:
            source, node, kids, child_index = self._stack[-1]
            if child_index >= len(kids):
                self._stack.pop()
                continue

            child_source = list.__getitem__(kids, child_index)
            child = self._build_source(child_source) \
                if self._bounded_pages \
                and isinstance(child_source, IndirectReference) \
                else kids[child_index]
            if not isinstance(child, Page) \
                    and getattr(child, "Kids", None) is None:
                # Validate before touching any traversal state so a failed
                # lookup can be retried and never silently skips the kid.
                raise ParserException(
                    "Malformed page tree: a Kids entry is not a page or a "
                    "page-tree node",
                    recovery_action="repair the page tree before navigating the PDF",
                )
            self._stack[-1][3] += 1
            child_source = self._compact_source(child_source, child)
            self._children_visited += 1
            if isinstance(child, Page):
                self._page_sources.append(child_source)
                self._pages.append(
                    child_source if self._bounded_pages else child
                )
                return child

            child_identity = self._source_identity(child_source)
            if child_identity in self._seen_nodes:
                raise ParserException(
                    "Cyclic page tree",
                    recovery_action="repair the page tree before navigating the PDF",
                )
            self._seen_nodes.add(child_identity)
            self._nodes_visited += 1
            self._stack.append(self._node_frame(child_source, child))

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
            page = self._build_source(self._pages[index])
            if not self._bounded_pages:
                self._pages[index] = page
            return page

        if self._complete:
            raise IndexError(number)

        while len(self._pages) <= index:
            try:
                self._discover_next()
            except IndexError:
                raise IndexError(number)
        page = self._build_source(self._pages[index])
        if not self._bounded_pages:
            self._pages[index] = page
        return page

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
            "pending_depth": len(
                self._stack if self._frontier is None else self._frontier
            ),
        }
