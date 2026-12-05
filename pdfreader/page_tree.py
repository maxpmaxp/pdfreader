"""Progressive page-tree traversal shared by document consumers."""

import logging
import operator

from .exceptions import NavigationException, ParserException
from .types.native import IndirectReference
from .types.objects import Page, PageTreeNode


log = logging.getLogger(__name__)


def _malformed(message):
    return ParserException(
        message,
        recovery_action="repair the page tree before navigating the PDF",
    )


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
        # Interior nodes already entered (each is entered once) and, within
        # them, the ones on the current path (a repeat there is a cycle).
        self._seen_nodes = set()
        self._open_nodes = set()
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

    def _current_root(self):
        root = self.document.root
        if not isinstance(root, dict):
            raise _malformed(
                "Malformed document catalog: the trailer /Root is not a "
                "dictionary"
            )
        return root

    def _current_root_source(self):
        root = self._current_root()
        if not self._bounded_pages:
            root.Pages
        try:
            source = dict.__getitem__(root, 'Pages')
        except (KeyError, TypeError):
            source = root.Pages
        if source is None:
            raise _malformed(
                "Malformed document catalog: /Pages is missing or null"
            )
        return source

    def _node_frame(self, source, node, child_index=0):
        if not isinstance(node, dict):
            raise _malformed(
                "Malformed page tree: a page-tree node is not a dictionary"
            )
        kids = node.get("Kids")
        if not isinstance(kids, list):
            raise _malformed(
                "Malformed page tree: a page-tree node has a missing or "
                "non-array /Kids"
            )
        return [source, node, kids, child_index]

    def _build_source(self, source):
        if self._bounded_pages and isinstance(source, IndirectReference):
            return self.document._page_tree_obj_by_ref(source)
        return self.document.build(source, lazy=True)

    def _build_root(self, source):
        if isinstance(source, IndirectReference):
            return self._build_source(source)
        return self._current_root().Pages

    def _reset(self, root_source=None):
        if root_source is None:
            root_source = self._current_root_source()
        # Build and validate before touching state so a failure leaves the
        # index unchanged and the next call raises again.
        root = self._build_root(root_source)
        frame = self._node_frame(root_source, root)
        self._root_source = root_source
        self._root_identity = self._source_identity(root_source)
        self._root = root
        self._pages = []
        self._page_sources = []
        self._stack = [frame]
        self._frontier = None
        self._seen_nodes = {self._root_identity}
        self._open_nodes = {self._root_identity}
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
        self._open_nodes = set(
            self._source_identity(frame[0]) for frame in self._stack
        )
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
        self._open_nodes = set()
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

    def _classify(self, child):
        """Return ``"page"``, ``"node"`` or ``None`` for a /Kids entry.

        ``/Type`` is the primary signal. A dictionary without one is a node
        when it has /Kids and a page otherwise; any other entry (a missing
        object, a non-dictionary, a dictionary of another type) is not part
        of the page tree.
        """
        if isinstance(child, Page):
            return "page"
        if not isinstance(child, dict):
            return None
        if getattr(child, "Kids", None) is not None:
            return "node"
        if dict.get(child, "Type") is None:
            return "page"
        return None

    def _as_page(self, child):
        if isinstance(child, Page) or not isinstance(child, dict):
            return child
        # a page without /Type (see _classify)
        if getattr(child, "Kids", None) is not None:
            return child
        return Page(self.document, list(dict.items(child)))

    def _pop_node(self):
        frame = self._stack.pop()
        self._open_nodes.discard(self._source_identity(frame[0]))

    def _discover_next(self):
        self._restore_frontier()
        while self._stack:
            source, node, kids, child_index = self._stack[-1]
            if child_index >= len(kids):
                self._pop_node()
                continue

            child_source = list.__getitem__(kids, child_index)
            child = self._build_source(child_source) \
                if self._bounded_pages \
                and isinstance(child_source, IndirectReference) \
                else kids[child_index]
            kind = self._classify(child)
            if kind is None:
                # One bad entry must not hide every later page.
                log.warning(
                    "Skipping a /Kids entry that is not a page or a "
                    "page-tree node: %r",
                    child_source if isinstance(child_source, IndirectReference)
                    else type(child).__name__,
                )
                self._stack[-1][3] += 1
                self._children_visited += 1
                continue
            if kind == "page":
                child = self._as_page(child)
            child_source = self._compact_source(child_source, child)
            identity = self._source_identity(child_source)
            if kind == "node" and identity in self._open_nodes:
                raise _malformed("Cyclic page tree")
            if kind == "node" and identity in self._seen_nodes:
                # Reachable twice (a DAG, not a cycle). Its pages count once:
                # visiting it again could multiply the work exponentially.
                log.warning(
                    "Skipping a page-tree node that is listed more than once"
                )
                self._stack[-1][3] += 1
                self._children_visited += 1
                continue
            # Validate before touching any traversal state so a failed
            # lookup can be retried and never silently skips the kid.
            frame = None if kind == "page" \
                else self._node_frame(child_source, child)
            self._stack[-1][3] += 1
            self._children_visited += 1
            if kind == "page":
                self._page_sources.append(child_source)
                self._pages.append(
                    child_source if self._bounded_pages else child
                )
                return child

            self._seen_nodes.add(identity)
            self._open_nodes.add(identity)
            self._nodes_visited += 1
            self._stack.append(frame)

        self._complete = True
        raise IndexError("page does not exist")

    def page(self, number):
        """Return the one-based page *number*, discovering only as needed."""
        if isinstance(number, bool):
            raise TypeError("page number must be an integer, not bool")
        number = operator.index(number)
        if getattr(self.document, "closed", False):
            raise NavigationException(
                "The document is closed; open it again to read pages",
                recovery_action="keep the document open while using it",
            )
        if number < 1:
            raise IndexError(number)
        self._ensure_current_root()
        self._lookups += 1

        index = number - 1
        if index < len(self._pages):
            self._cache_hits += 1
            page = self._as_page(self._build_source(self._pages[index]))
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
        page = self._as_page(self._build_source(self._pages[index]))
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
