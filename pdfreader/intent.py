"""Internal extraction intents used by selective page interpretation."""


class ExtractionIntent(object):
    """Describe the output that a page interpretation must produce.

    Ordinary viewers use ``None`` as their intent and therefore retain the
    historical full-rendering path. Streaming viewers create an explicit
    intent so handlers and resource maps can avoid work that cannot affect the
    selected record.
    """

    TEXT = "text"
    IMAGES = "images"
    ANNOTATIONS = "annotations"
    FORMS = "forms"
    DIAGNOSTICS = "diagnostics"
    METADATA = "metadata"
    FULL_RENDERING = "full_rendering"

    def __init__(self, categories):
        self.categories = tuple(categories)
        self._category_set = set(self.categories)
        self.full = self.FULL_RENDERING in self._category_set

    @classmethod
    def from_categories(cls, categories):
        return cls(categories)

    @classmethod
    def full_rendering(cls):
        return cls((cls.FULL_RENDERING,))

    @property
    def needs_text(self):
        return self.full or bool(
            self._category_set.intersection(
                (self.TEXT, self.DIAGNOSTICS)
            )
        )

    @property
    def needs_images(self):
        return self.full or self.IMAGES in self._category_set

    @property
    def needs_forms(self):
        return self.full or bool(
            self._category_set.intersection((self.FORMS, self.DIAGNOSTICS))
        )

    @property
    def needs_annotations(self):
        return self.full or self.ANNOTATIONS in self._category_set

    @property
    def needs_content(self):
        return self.needs_text or self.needs_images or self.needs_forms

    @property
    def resource_fields(self):
        """Resource dictionary fields that may affect this interpretation."""
        if self.full:
            return None

        fields = set()
        if self.needs_text:
            fields.update(("ExtGState", "Font", "Properties"))
        if self.needs_images or self.needs_forms:
            fields.add("XObject")
        if self.needs_images:
            # named colour spaces of inline images, resolved lazily by to_Pillow()
            fields.add("ColorSpace")
        return fields

    def for_form(self):
        """Return the intent required to build a requested form canvas."""
        if self.full:
            return self.full_rendering()
        if self.FORMS in self._category_set:
            categories = [self.TEXT, self.IMAGES, self.FORMS]
            if self.DIAGNOSTICS in self._category_set:
                categories.append(self.DIAGNOSTICS)
            return self.from_categories(categories)
        if self.DIAGNOSTICS in self._category_set:
            return self.from_categories((self.DIAGNOSTICS,))
        return self


DEFAULT_EXTRACTION_INTENT = ExtractionIntent.full_rendering()


__all__ = ("ExtractionIntent", "DEFAULT_EXTRACTION_INTENT")
