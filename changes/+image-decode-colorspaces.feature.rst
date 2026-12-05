``Image.to_Pillow()`` converts ``Separation``, ``DeviceN`` and ``Lab`` images and
``Indexed`` images with any base space (including ``DeviceCMYK``) to RGB colours
through the tint transform functions of types 0, 2, 3 and 4, and applies the
``/Decode`` array of RGB, CMYK, ``Indexed``, ``Separation``, ``DeviceN``, ``Lab``
and JPEG images. The page resources that name the colour space of an inline
image can be passed as ``to_Pillow(resources=...)``. An unsupported colour space
or function raises ``ImageConversionError`` instead of returning wrong colours
(issue #249)
