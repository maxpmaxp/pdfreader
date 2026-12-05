CCITT uncompressed mode (Group 4) is decoded correctly: rows are no longer shifted by
one pixel, pixel polarity follows ITU-T T.6 and the exit codes carry the right
number of pixels. ``to_Pillow()`` cuts CCITT rows decoded with ``/Columns`` larger
than ``/Width`` to the width of the image, and raises ``ImageConversionError`` when
``Columns`` is smaller, instead of returning misaligned rows (issue #249)
