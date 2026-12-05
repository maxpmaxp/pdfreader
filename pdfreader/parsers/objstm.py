from ..types import IndirectObject
from .base import BasicTypesParser


class ObjStmParser(BasicTypesParser):

    def index(self, n_objects):
        """Return ``(object number, relative offset)`` header entries."""
        entries = []
        for unused in range(n_objects):
            self.maybe_spaces_or_comments()
            number = self.non_negative_int()
            self.maybe_spaces_or_comments()
            offset = self.non_negative_int()
            entries.append((number, offset))
        return entries

    def object_at(self, number, first_offset, offset):
        """Parse one compressed object without visiting adjacent objects."""
        if not isinstance(first_offset, int) or isinstance(first_offset, bool) or first_offset < 0:
            self.on_parser_error("Invalid /First of an object stream")
        self.reset(first_offset + offset)
        return IndirectObject(number, 0, self.object())

    def objects(self, first_offset, n_objects):
        for number, offset in self.index(n_objects):
            yield self.object_at(number, first_offset, offset)
