from io import BytesIO

from PIL import Image

filter_names = ('DCTDecode', 'DCT')

ADOBE_YCCK_MARKER = (b"\xff\xee\x00\x0eAdobe\x00\x64\x00\x00\x00\x00"
                     b"\x02")
CMYK_INVERT_TABLE = tuple(range(255, -1, -1)) * 4


def decode(binary, params=None):
    with Image.open(BytesIO(binary)) as image:
        convert_to_rgb = False
        if "adobe_transform" not in image.info:
            default_transform = 1 if image.mode == "RGB" else 0
            color_transform = (params or {}).get(
                "ColorTransform", default_transform)
            component_ids = tuple(layer[0] for layer in image.layer)
            if (image.mode == "RGB" and color_transform == 0 and
                    component_ids != (82, 71, 66)):
                image.draft("YCbCr", image.size)
            elif (image.mode == "RGB" and color_transform == 1 and
                  component_ids == (82, 71, 66)):
                convert_to_rgb = True
            elif image.mode == "CMYK" and color_transform == 1:
                marked = binary[:2] + ADOBE_YCCK_MARKER + binary[2:]
                with Image.open(BytesIO(marked)) as converted:
                    converted.load()
                    return converted.point(CMYK_INVERT_TABLE).tobytes()
        image.load()
        if image.mode == "CMYK":
            return image.point(CMYK_INVERT_TABLE).tobytes()
        data = image.tobytes()
        if convert_to_rgb:
            with Image.frombytes("YCbCr", image.size, data) as components:
                data = components.convert("RGB").tobytes()
        return data
