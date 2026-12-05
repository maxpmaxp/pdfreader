``Image.to_Pillow()`` raises ``ImageConversionError`` for an image without a colour
space, a colour space it cannot read or a malformed ``/Decode`` array instead of
returning a palette image with the default palette (issue #249)
