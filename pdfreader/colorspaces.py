""" PDF colour spaces and functions for the conversion of image samples to RGB.

    Used by :meth:`pdfreader.pillow.PILImageMixin.to_Pillow`. Only what an image needs is
    implemented: the decoding of samples (``/Decode``, ISO 32000-1, 8.9.5.2), the colour
    spaces of 8.6 and the functions of 7.10 (types 0, 2, 3 and 4) that tint transforms use.
    Everything a file can make unbounded is bounded, and every unsupported or damaged
    construct raises :class:`~pdfreader.exceptions.ImageConversionError`.
"""
import logging
import math
import re
from decimal import Decimal

from .exceptions import ImageConversionError
from .types.native import HexString, Stream

log = logging.getLogger(__name__)

# Colour space abbreviations of inline images (ISO 32000-1, 8.9.7, table 93)
INLINE_COLORSPACES = {
    'G': 'DeviceGray',
    'RGB': 'DeviceRGB',
    'CMYK': 'DeviceCMYK',
    'I': 'Indexed',
}
DEVICE_KINDS = {
    'DeviceGray': 'L', 'DeviceGrey': 'L', 'CalGray': 'L', 'CalGrey': 'L',
    'DeviceRGB': 'RGB', 'CalRGB': 'RGB',
    'DeviceCMYK': 'CMYK', 'CalCMYK': 'CMYK',
}
#: Deepest nesting of colour spaces and of functions that is followed
MAX_DEPTH = 8
#: Most function objects (sub-functions of stitching functions) of one tint transform
MAX_FUNCTIONS = 256
#: Most inputs of a sampled function (a lookup visits two samples per input)
MAX_SAMPLED_INPUTS = 4
#: Most components of a DeviceN space and most inputs or outputs of a function (ISO 32000-1, 8.6.6.5)
MAX_COMPONENTS = 32
#: Largest PostScript calculator function (tokens) and its operand stack (ISO 32000-1, 7.10.5)
MAX_CALCULATOR_TOKENS = 4096
MAX_CALCULATOR_STACK = 100
MAX_CALCULATOR_NESTING = 32
#: Most steps (executed tokens) of one evaluation of a calculator function
MAX_CALCULATOR_STEPS = 4 * MAX_CALCULATOR_TOKENS
#: Pixel conversions are cached per distinct colour up to this many entries
_MAX_CACHED_COLORS = 1 << 18
_CHUNK_PIXELS = 1 << 16


def _error(message, recovery_action="skip the image"):
    return ImageConversionError(message, recovery_action=recovery_action)


def to_number(value, what="value"):
    """ float of a PDF number, ImageConversionError for anything else """
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise _error("{} is not a number: {!r}".format(what, value))
    number = float(value)
    if math.isnan(number) or math.isinf(number):
        raise _error("{} is not a finite number: {!r}".format(what, value))
    return number


def _numbers(value, what, count=None, minimum=0):
    if not isinstance(value, (list, tuple)) or isinstance(value, (str, bytes)):
        raise _error("{} is not an array".format(what))
    result = [to_number(item, what) for item in value]
    if (count is not None and len(result) != count) or len(result) < minimum:
        raise _error("{} has {} entries, {} expected".format(
            what, len(result), count if count is not None else "at least {}".format(minimum)))
    return result


def _entry(obj, key):
    """ Dictionary entry of a stream or a dictionary (resolved when the object resolves them) """
    if isinstance(obj, Stream):
        return getattr(obj, key)
    if hasattr(obj, 'get'):
        return obj.get(key)
    return None


def _byte(value):
    return 0 if value <= 0 else 255 if value >= 1 else int(value * 255 + 0.5)


def _interpolate(x, xmin, xmax, ymin, ymax):
    if xmax == xmin:
        return ymin
    return ymin + (x - xmin) * (ymax - ymin) / (xmax - xmin)


def _clip(value, low, high):
    return low if value < low else high if value > high else value


##  Functions (ISO 32000-1, 7.10)

_CUBIC_WARNED = set()
_MAX_CUBIC_WARNED = 64


def _warn_cubic_ignored(data, size):
    """ Logs once for every distinct function (the same tint transform is parsed again for every
        image that uses it) that Order 3 is read as linear interpolation """
    key = (hash(data), len(data), tuple(size))
    if key in _CUBIC_WARNED:
        return
    if len(_CUBIC_WARNED) >= _MAX_CUBIC_WARNED:
        _CUBIC_WARNED.clear()
    _CUBIC_WARNED.add(key)
    log.warning("A sampled function asks for cubic spline interpolation (Order 3) with %s samples; "
                "pdfreader interpolates linearly between its samples", "x".join(map(str, size)))


class Function(object):
    """ A function of ``n_in`` inputs and ``n_out`` outputs; called with a list of numbers """

    n_in = n_out = 0

    def __init__(self, domain, rng):
        self.domain = domain
        self.range = rng

    def __call__(self, inputs):
        if len(inputs) != self.n_in:
            raise _error("A function of {} inputs was called with {}".format(self.n_in, len(inputs)))
        domain = self.domain
        clipped = [_clip(x, domain[2 * i], domain[2 * i + 1]) for i, x in enumerate(inputs)]
        try:
            outputs = self._evaluate(clipped)
            if self.range:
                outputs = [_clip(y, self.range[2 * i], self.range[2 * i + 1]) for i, y in enumerate(outputs)]
        except (ArithmeticError, ValueError, IndexError, TypeError) as error:
            raise _error("A function cannot be evaluated: {}".format(error)) from error
        return outputs


class ExponentialFunction(Function):
    """ Type 2 """

    def __init__(self, domain, rng, c0, c1, exponent):
        Function.__init__(self, domain, rng)
        self.n_in, self.n_out = 1, len(c0)
        self.c0, self.c1, self.exponent = c0, c1, exponent

    def _evaluate(self, xs):
        x = xs[0]
        factor = x ** self.exponent
        if isinstance(factor, complex):
            raise ValueError("a negative input with a fractional exponent")
        return [a + factor * (b - a) for a, b in zip(self.c0, self.c1)]


class StitchingFunction(Function):
    """ Type 3 """

    def __init__(self, domain, rng, functions, bounds, encode):
        Function.__init__(self, domain, rng)
        self.n_in, self.n_out = 1, functions[0].n_out
        self.functions, self.bounds, self.encode = functions, bounds, encode

    def _evaluate(self, xs):
        x = xs[0]
        k = len(self.functions)
        index = 0
        while index < k - 1 and x >= self.bounds[index]:
            index += 1
        low = self.domain[0] if index == 0 else self.bounds[index - 1]
        high = self.domain[1] if index == k - 1 else self.bounds[index]
        x = _interpolate(x, low, high, self.encode[2 * index], self.encode[2 * index + 1])
        return self.functions[index]([x])


class SampledFunction(Function):
    """ Type 0, multilinear interpolation of the samples.

        ``Order 3`` (cubic spline) is read as ``Order 1``: ISO 32000-1, 7.10.2 does not say which
        spline (end conditions, how it extends to several inputs), so there is no result to be
        correct about, and linear interpolation passes through the same samples.
        ``cubic_ignored`` is True for a function whose dictionary asked for it. """

    cubic_ignored = False

    def __init__(self, domain, rng, size, bits, encode, decode, data):
        Function.__init__(self, domain, rng)
        self.n_in, self.n_out = len(size), len(rng) // 2
        self.size, self.bits, self.encode, self.decode, self.data = size, bits, encode, decode, data
        self.strides = []
        stride = 1
        for count in size:
            self.strides.append(stride)
            stride *= count

    def _sample(self, position, output):
        offset = (position * self.n_out + output) * self.bits
        first = offset // 8
        count = (offset % 8 + self.bits + 7) // 8
        value = int.from_bytes(self.data[first:first + count], 'big')
        return (value >> (count * 8 - offset % 8 - self.bits)) & ((1 << self.bits) - 1)

    def _evaluate(self, xs):
        corners = [(0, 1.0)]
        for i, x in enumerate(xs):
            position = _interpolate(x, self.domain[2 * i], self.domain[2 * i + 1],
                                    self.encode[2 * i], self.encode[2 * i + 1])
            position = _clip(position, 0, self.size[i] - 1)
            low = int(math.floor(position))
            fraction = position - low
            high = min(low + 1, self.size[i] - 1)
            stride = self.strides[i]
            updated = []
            for offset, weight in corners:
                if fraction < 1:
                    updated.append((offset + low * stride, weight * (1 - fraction)))
                if fraction > 0 and high != low:
                    updated.append((offset + high * stride, weight * fraction))
            corners = updated or corners
        top = (1 << self.bits) - 1
        result = []
        for output in range(self.n_out):
            total = sum(weight * self._sample(offset, output) for offset, weight in corners)
            result.append(_interpolate(total, 0, top, self.decode[2 * output], self.decode[2 * output + 1]))
        return result


_CALCULATOR_TOKEN = re.compile(rb'[{}]|%[^\r\n]*|[^\s{}%]+')


def _parse_calculator(source):
    stack = [[]]
    started = False
    count = 0
    for match in _CALCULATOR_TOKEN.finditer(source):
        token = match.group()
        count += 1
        if count > MAX_CALCULATOR_TOKENS:
            raise _error("The PostScript calculator function is too long")
        if token.startswith(b'%'):
            continue
        if token == b'{':
            if len(stack) > MAX_CALCULATOR_NESTING:
                raise _error("The PostScript calculator function is nested too deeply")
            stack.append([])
            started = True
        elif token == b'}':
            if len(stack) < 2:
                raise _error("The PostScript calculator function is not balanced")
            block = stack.pop()
            stack[-1].append(block)
        else:
            if not started:
                raise _error("The PostScript calculator function does not start with '{'")
            text = token.decode('latin-1')
            try:
                value = int(text)
            except ValueError:
                try:
                    value = float(text)
                except ValueError:
                    value = text
            if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                raise _error("The PostScript calculator function has an invalid number")
            stack[-1].append(value)
    if len(stack) != 1 or len(stack[0]) != 1 or not isinstance(stack[0][0], list):
        raise _error("The PostScript calculator function is not a single {...} block")
    return stack[0][0]


class CalculatorFunction(Function):
    """ Type 4, PostScript calculator. There are no loops, but a block on the stack can be copied
        and run several times, so the steps of one evaluation are counted and limited """

    def __init__(self, domain, rng, program):
        Function.__init__(self, domain, rng)
        self.n_in, self.n_out = len(domain) // 2, len(rng) // 2
        self.program = program

    def _evaluate(self, xs):
        stack = list(xs)
        self._steps = 0
        self._run(self.program, stack)
        if len(stack) < self.n_out:
            raise ValueError("the calculator left {} values, {} expected".format(len(stack), self.n_out))
        return [to_number(v, "calculator result") for v in stack[len(stack) - self.n_out:]]

    def _run(self, program, stack):
        for item in program:
            self._steps += 1
            if self._steps > MAX_CALCULATOR_STEPS:
                raise ValueError("the calculator ran too long")
            if isinstance(item, (int, float, list)):
                stack.append(item)
            else:
                self._operator(item, stack)
            if len(stack) > MAX_CALCULATOR_STACK:
                raise ValueError("operand stack overflow")

    @staticmethod
    def _limit(value):
        """ PostScript integers have 32 bits; a result outside them becomes a real number, so
            repeated squaring cannot grow an integer without bound (a real overflows to an error) """
        if isinstance(value, int) and not isinstance(value, bool) and not -2 ** 31 <= value < 2 ** 31:
            return float(value)
        return value

    @staticmethod
    def _int(value):
        if isinstance(value, bool) or not isinstance(value, int):
            if isinstance(value, float) and value == int(value):
                return int(value)
            raise TypeError("an integer is needed")
        return value

    def _operator(self, op, stack):
        pop = stack.pop
        if op in ('add', 'sub', 'mul', 'div', 'idiv', 'mod', 'exp', 'atan', 'eq', 'ne', 'gt', 'ge', 'lt',
                  'le', 'and', 'or', 'xor', 'bitshift'):
            b = pop()
            a = pop()
            if isinstance(a, list) or isinstance(b, list):
                raise TypeError("a block is not a number")
            if op == 'add':
                stack.append(self._limit(a + b))
            elif op == 'sub':
                stack.append(self._limit(a - b))
            elif op == 'mul':
                stack.append(self._limit(a * b))
            elif op == 'div':
                stack.append(a / b)
            elif op == 'idiv':
                a, b = self._int(a), self._int(b)
                stack.append(abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1))
            elif op == 'mod':
                a, b = self._int(a), self._int(b)
                stack.append(int(math.fmod(a, b)))
            elif op == 'exp':
                result = float(a) ** float(b)
                if isinstance(result, complex):
                    raise ValueError("exp of a negative base")
                stack.append(result)
            elif op == 'atan':
                stack.append(math.degrees(math.atan2(a, b)) % 360.0)
            elif op in ('eq', 'ne', 'gt', 'ge', 'lt', 'le'):
                stack.append({'eq': a == b, 'ne': a != b, 'gt': a > b, 'ge': a >= b,
                              'lt': a < b, 'le': a <= b}[op])
            elif op == 'bitshift':
                a, b = self._int(a), self._int(b)
                if abs(b) > 64:
                    raise ValueError("bitshift out of range")
                # 32 bit integers, zero bits are shifted in (also into a negative number)
                shifted = ((a & 0xFFFFFFFF) << b if b >= 0 else (a & 0xFFFFFFFF) >> -b) & 0xFFFFFFFF
                stack.append(shifted - (1 << 32) if shifted >= 1 << 31 else shifted)
            elif isinstance(a, bool) and isinstance(b, bool):
                stack.append({'and': a and b, 'or': a or b, 'xor': a != b}[op])
            else:
                a, b = self._int(a), self._int(b)
                stack.append({'and': a & b, 'or': a | b, 'xor': a ^ b}[op])
        elif op in ('abs', 'neg', 'ceiling', 'floor', 'round', 'truncate', 'sqrt', 'sin', 'cos', 'ln',
                    'log', 'cvi', 'cvr', 'not'):
            a = pop()
            if isinstance(a, list):
                raise TypeError("a block is not a number")
            if op == 'abs':
                stack.append(self._limit(abs(a)))
            elif op == 'neg':
                stack.append(self._limit(-a))
            elif op in ('ceiling', 'floor', 'round', 'truncate'):
                if isinstance(a, int):
                    stack.append(a)
                else:
                    fn = {'ceiling': math.ceil, 'floor': math.floor, 'truncate': math.trunc,
                          'round': lambda v: math.floor(v + 0.5)}[op]
                    stack.append(float(fn(a)))
            elif op == 'sqrt':
                stack.append(math.sqrt(a))
            elif op == 'sin':
                stack.append(math.sin(math.radians(a)))
            elif op == 'cos':
                stack.append(math.cos(math.radians(a)))
            elif op == 'ln':
                stack.append(math.log(a))
            elif op == 'log':
                stack.append(math.log10(a))
            elif op == 'cvi':
                stack.append(math.trunc(a))
            elif op == 'cvr':
                stack.append(float(a))
            elif isinstance(a, bool):
                stack.append(not a)
            else:
                stack.append(~self._int(a))
        elif op == 'true':
            stack.append(True)
        elif op == 'false':
            stack.append(False)
        elif op == 'pop':
            pop()
        elif op == 'dup':
            stack.append(stack[-1])
        elif op == 'exch':
            stack[-1], stack[-2] = stack[-2], stack[-1]
        elif op == 'copy':
            count = self._int(pop())
            if count < 0 or count > len(stack) or len(stack) + count > MAX_CALCULATOR_STACK:
                raise ValueError("invalid copy count")
            stack.extend(stack[len(stack) - count:])
        elif op == 'index':
            index = self._int(pop())
            if index < 0 or index >= len(stack):
                raise ValueError("invalid index")
            stack.append(stack[-1 - index])
        elif op == 'roll':
            shift = self._int(pop())
            count = self._int(pop())
            if count < 0 or count > len(stack):
                raise ValueError("invalid roll count")
            if count:
                shift %= count
                if shift:
                    group = stack[len(stack) - count:]
                    stack[len(stack) - count:] = group[-shift:] + group[:-shift]
        elif op == 'if':
            block, flag = pop(), pop()
            if not isinstance(block, list) or not isinstance(flag, bool):
                raise TypeError("if needs a boolean and a block")
            if flag:
                self._run(block, stack)
        elif op == 'ifelse':
            second, first, flag = pop(), pop(), pop()
            if not (isinstance(first, list) and isinstance(second, list) and isinstance(flag, bool)):
                raise TypeError("ifelse needs a boolean and two blocks")
            self._run(first if flag else second, stack)
        else:
            raise ValueError("unsupported operator {!r}".format(op))


def _check_range(rng, outputs):
    if rng is not None and len(rng) != 2 * outputs:
        raise _error("The function Range has {} pairs for {} outputs".format(len(rng) // 2, outputs))


def parse_function(obj, _depth=0, _budget=None):
    """ Function object of a PDF function dictionary or stream """
    if _budget is None:
        _budget = [MAX_FUNCTIONS]
    _budget[0] -= 1
    if _depth > MAX_DEPTH or _budget[0] < 0:
        raise _error("The function is nested too deeply or has too many parts")
    if not isinstance(obj, (Stream, dict)) and not hasattr(obj, 'get'):
        raise _error("The function is not a dictionary or a stream")
    kind = _entry(obj, 'FunctionType')
    domain = _numbers(_entry(obj, 'Domain'), "The function Domain", minimum=2)
    if len(domain) % 2:
        raise _error("The function Domain has an odd number of entries")
    rng = _entry(obj, 'Range')
    rng = _numbers(rng, "The function Range", minimum=2) if rng is not None else None
    if rng is not None and len(rng) % 2:
        raise _error("The function Range has an odd number of entries")
    if len(domain) > 2 * MAX_COMPONENTS or (rng is not None and len(rng) > 2 * MAX_COMPONENTS):
        raise _error("The function has more than {} inputs or outputs".format(MAX_COMPONENTS))

    if kind == 2:
        c0 = _entry(obj, 'C0')
        c1 = _entry(obj, 'C1')
        c0 = _numbers(c0, "The function C0", minimum=1) if c0 is not None else [0.0]
        c1 = _numbers(c1, "The function C1", minimum=1) if c1 is not None else [1.0]
        if len(c0) != len(c1) or len(domain) != 2:
            raise _error("The exponential function has inconsistent C0, C1 and Domain")
        exponent = to_number(_entry(obj, 'N'), "The function N")
        if exponent != int(exponent) and domain[0] < 0:
            raise _error("The exponential function has a fractional exponent and a negative domain")
        _check_range(rng, len(c0))
        return ExponentialFunction(domain, rng, c0, c1, exponent)

    if kind == 3:
        subs = _entry(obj, 'Functions')
        if not isinstance(subs, (list, tuple)) or not subs or len(domain) != 2:
            raise _error("The stitching function needs a Domain of one input and Functions")
        functions = [parse_function(f, _depth + 1, _budget) for f in subs]
        k = len(functions)
        bounds = _numbers(_entry(obj, 'Bounds'), "The function Bounds", k - 1)
        encode = _numbers(_entry(obj, 'Encode'), "The function Encode", 2 * k)
        if any(f.n_in != 1 or f.n_out != functions[0].n_out for f in functions):
            raise _error("The sub-functions of a stitching function have different shapes")
        if any(b < a for a, b in zip(bounds, bounds[1:])) or (
                bounds and (bounds[0] < domain[0] or bounds[-1] > domain[1])):
            raise _error("The Bounds of a stitching function are not ascending within its Domain")
        _check_range(rng, functions[0].n_out)
        return StitchingFunction(domain, rng, functions, bounds, encode)

    if kind == 0:
        if rng is None or not isinstance(obj, Stream):
            raise _error("A sampled function is a stream with a Range")
        inputs = len(domain) // 2
        if inputs > MAX_SAMPLED_INPUTS:
            raise _error("A sampled function with {} inputs is not supported".format(inputs))
        size = _numbers(_entry(obj, 'Size'), "The function Size", inputs)
        if any(s != int(s) or s < 1 for s in size):
            raise _error("The function Size has an invalid entry")
        size = [int(s) for s in size]
        bits = _entry(obj, 'BitsPerSample')
        if bits not in (1, 2, 4, 8, 12, 16, 24, 32) or isinstance(bits, bool):
            raise _error("The function BitsPerSample is invalid: {!r}".format(bits))
        encode = _entry(obj, 'Encode')
        encode = _numbers(encode, "The function Encode", 2 * inputs) if encode is not None else [
            v for s in size for v in (0.0, s - 1.0)]
        decode = _entry(obj, 'Decode')
        decode = _numbers(decode, "The function Decode", len(rng)) if decode is not None else list(rng)
        order = _entry(obj, 'Order')
        cubic = order == 3 and not isinstance(order, bool) and any(count >= 3 for count in size)
        outputs = len(rng) // 2
        needed_bits = outputs * bits
        for s in size:
            needed_bits *= s
        data = bytes(obj.filtered)
        if needed_bits > len(data) * 8:
            raise _error("The sampled function needs {} bytes of samples but has {}".format(
                (needed_bits + 7) // 8, len(data)))
        function = SampledFunction(domain, rng, size, bits, encode, decode, data)
        if cubic:
            function.cubic_ignored = True
            _warn_cubic_ignored(data, size)
        return function

    if kind == 4:
        if rng is None or not isinstance(obj, Stream):
            raise _error("A PostScript calculator function is a stream with a Range")
        return CalculatorFunction(domain, rng, _parse_calculator(bytes(obj.filtered)))

    raise _error("Unsupported function type {!r}".format(kind))


##  Colour spaces (ISO 32000-1, 8.6)

class ColorSpace(object):
    """ A colour space; ``to_rgb`` turns the components of a colour in their natural ranges into RGB bytes """

    n = 1
    name = None

    def default_decode(self, bits):
        return [(0.0, 1.0)] * self.n

    def to_rgb(self, components):
        raise NotImplementedError


class DeviceSpace(ColorSpace):
    """ DeviceGray, DeviceRGB, DeviceCMYK, with CalGray, CalRGB and ICCBased treated as their devices """

    def __init__(self, kind, name=None):
        self.kind = kind  # the Pillow mode of the image: L, RGB or CMYK
        self.n = {'L': 1, 'RGB': 3, 'CMYK': 4}[kind]
        self.name = name or kind

    def to_rgb(self, c):
        if self.kind == 'L':
            v = _byte(c[0])
            return v, v, v
        if self.kind == 'RGB':
            return _byte(c[0]), _byte(c[1]), _byte(c[2])
        # ISO 32000-1, 10.3.5: red = 1 - min(1, cyan + black), and so on
        k = c[3]
        return tuple(_byte(1 - min(1.0, _clip(c[i], 0, 1) + _clip(k, 0, 1))) for i in range(3))


# XYZ (D50) to linear sRGB, the Bradford-adapted matrix for the D50 white point
_XYZ_D50_TO_SRGB = ((3.1338561, -1.6168667, -0.4906146),
                    (-0.9787684, 1.9161415, 0.0334540),
                    (0.0719453, -0.2289914, 1.4052427))
_D50 = (0.96422, 1.0, 0.82521)


def _srgb_gamma(v):
    v = _clip(v, 0.0, 1.0)
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


class LabSpace(ColorSpace):
    """ CIE 1976 L*a*b* (8.6.5.4) converted with the formulas of the standard, then
        adapted from the WhitePoint to D50 and converted to sRGB """
    n = 3
    name = 'Lab'

    def __init__(self, white, rng):
        self.white, self.range = white, rng

    def default_decode(self, bits):
        r = self.range
        return [(0.0, 100.0), (r[0], r[1]), (r[2], r[3])]

    def to_rgb(self, c):
        lightness = _clip(c[0], 0.0, 100.0)
        a = _clip(c[1], self.range[0], self.range[1])
        b = _clip(c[2], self.range[2], self.range[3])
        m = (lightness + 16) / 116
        l, n = m + a / 500, m - b / 200

        def g(x):
            return x ** 3 if x >= 6.0 / 29 else (108.0 / 841) * (x - 4.0 / 29)

        # X = Xw g(L), Y = Yw g(M), Z = Zw g(N) relative to the WhitePoint; scaling the white
        # point to the D50 white point (von Kries in XYZ) leaves g(L) * D50 white
        xyz = (g(l) * _D50[0], g(m) * _D50[1], g(n) * _D50[2])
        return tuple(_byte(_srgb_gamma(sum(row[i] * xyz[i] for i in range(3))))
                     for row in _XYZ_D50_TO_SRGB)


def _linear_to_byte(v):
    # NaN (an infinite matrix entry times zero) is black
    return 0 if v != v else _byte(_srgb_gamma(v))


def _white_balanced_rgb(x, y, z, white):
    """ sRGB bytes of CIE XYZ relative to ``white``: the white point is scaled to the D50 white
        point (the same von Kries scaling in XYZ as of Lab), then converted with the D50 matrix
        to linear sRGB and encoded with the sRGB curve, so the white point comes out white """
    xyz = (x * _D50[0] / white[0], y * _D50[1] / white[1], z * _D50[2] / white[2])
    return tuple(_linear_to_byte(sum(row[i] * xyz[i] for i in range(3))) for row in _XYZ_D50_TO_SRGB)


class CalGraySpace(ColorSpace):
    """ CalGray (8.6.5.2), approximated: ``Y = A ** Gamma`` relative to the white point, and the gray
        of that luminance in sRGB. ``BlackPoint`` is not used. """
    n = 1
    name = 'CalGray'

    def __init__(self, white, gamma):
        self.white, self.gamma = white, gamma

    def to_rgb(self, c):
        luminance = _clip(c[0], 0.0, 1.0) ** self.gamma
        # the white point (Xw, 1, Zw) scaled by the luminance is gray in sRGB: R = G = B = Y
        v = _linear_to_byte(luminance)
        return v, v, v


class CalRGBSpace(ColorSpace):
    """ CalRGB (8.6.5.3), approximated: ``A' = A ** GammaR`` (and B, C), ``XYZ = Matrix * (A', B', C')``
        relative to the white point, then as for Lab. ``BlackPoint`` is not used. """
    n = 3
    name = 'CalRGB'

    def __init__(self, white, gamma, matrix):
        self.white, self.gamma, self.matrix = white, gamma, matrix

    def to_rgb(self, c):
        a, b, d = (_clip(v, 0.0, 1.0) ** g for v, g in zip(c, self.gamma))
        m = self.matrix
        return _white_balanced_rgb(m[0] * a + m[3] * b + m[6] * d,
                                   m[1] * a + m[4] * b + m[7] * d,
                                   m[2] * a + m[5] * b + m[8] * d, self.white)


class RangedDeviceSpace(ColorSpace):
    """ An ICCBased space whose ``Range`` is not 0..1: components are limited to the Range
        (8.6.5.5), which is also the default ``Decode`` (8.9.5.2). As the Alternate does for an
        unsupported profile, the limited values are used unchanged as the components of the
        gray, RGB or CMYK device space (which limits them to 0..1 itself) """

    def __init__(self, device, rng):
        self.device, self.n, self.name = device, device.n, device.name
        self.range = [(rng[i], rng[i + 1]) for i in range(0, len(rng), 2)]

    def default_decode(self, bits):
        return list(self.range)

    def to_rgb(self, c):
        return self.device.to_rgb([_clip(v, lo, hi) for v, (lo, hi) in zip(c, self.range)])


class TintSpace(ColorSpace):
    """ Separation (one colorant) and DeviceN: components go through the tint transform
        to the alternate space """

    def __init__(self, name, n, alternate, function):
        self.name, self.n, self.alternate, self.function = name, n, alternate, function

    def to_rgb(self, c):
        return self.alternate.to_rgb(self.function(list(c)))


class IndexedSpace(ColorSpace):
    """ Indexed: samples are indexes into the lookup table of colours of the base space """
    n = 1
    name = 'Indexed'

    def __init__(self, base, hival, lookup):
        self.base, self.hival, self.lookup = base, hival, lookup

    def default_decode(self, bits):
        return [(0.0, float((1 << bits) - 1))]

    def entry(self, index):
        """ RGB bytes of the table entry; components missing from a short table are 0 """
        n = self.base.n
        start = index * n
        raw = self.lookup[start:start + n]
        raw = raw + bytes(n - len(raw))
        decode = self.base.default_decode(8)
        return self.base.to_rgb([lo + v * (hi - lo) / 255.0 for v, (lo, hi) in zip(raw, decode)])

    def palette(self, size=None, mapping=None):
        """ RGB palette bytes: the hival + 1 entries, or ``size`` entries of ``mapping``
            (a function from the index to a table index, clamped to hival) """
        if mapping is None and isinstance(self.base, DeviceSpace) and self.base.kind == 'RGB':
            # the table is the palette
            table = self.lookup[:3 * (self.hival + 1)]
            return table + bytes(3 * (self.hival + 1) - len(table))
        entries = [bytes(self.entry(i)) for i in range(self.hival + 1)]
        if mapping is None:
            return b"".join(entries)
        return b"".join(entries[_clip(mapping(i), 0, self.hival)] for i in range(size))


def _expand(name):
    return INLINE_COLORSPACES.get(name, name) if isinstance(name, str) else name


def _lookup_bytes(lookup):
    if isinstance(lookup, Stream):
        lookup = lookup.filtered
    elif isinstance(lookup, HexString):
        lookup = lookup.to_bytes()
    if not isinstance(lookup, (bytes, bytearray)):
        raise _error("The Indexed colour space has an unusable lookup table")
    return bytes(lookup)


def _positive_numbers(value, what, count):
    """ ``count`` positive numbers, or None when the entry is missing or unusable """
    if value is None:
        return None
    numbers = _numbers(value, what, count)
    if any(v <= 0 for v in numbers):
        raise _error("{} is not positive".format(what))
    return numbers


def _calibrated_space(family, parameters):
    """ CalGray or CalRGB space of its parameter dictionary. A missing or unusable dictionary is not
        an error: the image is read as the device space of the same name, as it always was. """
    if not hasattr(parameters, 'get'):
        return None
    try:
        white = _numbers(parameters.get('WhitePoint'), "The WhitePoint", 3)
        if white[0] <= 0 or white[1] != 1 or white[2] <= 0:
            return None
        if family == 'CalRGB':
            gamma = _positive_numbers(parameters.get('Gamma'), "The CalRGB Gamma", 3) or [1.0] * 3
            matrix = parameters.get('Matrix')
            matrix = _numbers(matrix, "The CalRGB Matrix", 9) if matrix is not None else [
                1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
            return CalRGBSpace(white, gamma, matrix)
        gamma = parameters.get('Gamma')
        gamma = _positive_numbers([gamma], "The CalGray Gamma", 1)[0] if gamma is not None else 1.0
        return CalGraySpace(white, gamma)
    except ImageConversionError:
        return None


def _icc_range(profile, components):
    """ The Range of an ICCBased space when it is usable and not the default 0..1, else None """
    rng = _entry(profile, 'Range')
    if rng is None:
        return None
    try:
        rng = _numbers(rng, "The ICCBased Range", 2 * components)
    except ImageConversionError:
        return None
    if any(rng[i] > rng[i + 1] for i in range(0, len(rng), 2)):
        return None
    return None if rng == [0.0, 1.0] * components else rng


def resolve_colorspace(cs, named=None, _depth=0):
    """ ColorSpace object of the /ColorSpace entry of an image.

        :param cs: name or array, inline image abbreviations accepted
        :param named: function from a name to the colour space of the resource dictionary, or None
    """
    if _depth > MAX_DEPTH:
        raise _error("The colour space is nested too deeply")
    if cs is None:
        raise _error("The image has no ColorSpace")
    if isinstance(cs, str):
        name = _expand(cs)
        if name in DEVICE_KINDS:
            return DeviceSpace(DEVICE_KINDS[name], name)
        found = named(cs) if named is not None else None
        if found is None and name in ('Pattern', 'Indexed', 'Separation', 'DeviceN', 'Lab', 'ICCBased'):
            raise _error("The colour space {} cannot be used as a plain name".format(name))
        if found is None:
            raise _error("Unknown colour space name {!r}".format(cs),
                         "skip the image or pass the page resources to to_Pillow(resources=...)")
        return resolve_colorspace(found, named, _depth + 1)
    if not isinstance(cs, (list, tuple)) or not cs or not isinstance(cs[0], str):
        raise _error("Unusable colour space {!r}".format(cs))

    family = _expand(cs[0])
    if family in ('CalGray', 'CalGrey', 'CalRGB'):
        calibrated = _calibrated_space(family, cs[1] if len(cs) > 1 else None)
        if calibrated is not None:
            return calibrated
    if family in DEVICE_KINDS:
        return DeviceSpace(DEVICE_KINDS[family], family)
    if family == 'Lab':
        parameters = cs[1] if len(cs) > 1 else None
        if not hasattr(parameters, 'get'):
            raise _error("The Lab colour space has no parameter dictionary")
        white = _numbers(parameters.get('WhitePoint'), "The Lab WhitePoint", 3)
        if white[0] <= 0 or white[1] != 1 or white[2] <= 0:
            raise _error("The Lab WhitePoint is invalid")
        rng = parameters.get('Range')
        rng = _numbers(rng, "The Lab Range", 4) if rng is not None else [-100.0, 100.0, -100.0, 100.0]
        if rng[0] > rng[1] or rng[2] > rng[3]:
            raise _error("The Lab Range is invalid")
        return LabSpace(white, rng)
    if family == 'ICCBased':
        profile = cs[1] if len(cs) > 1 else None
        components = _entry(profile, 'N') if profile is not None else None
        if components not in (1, 3, 4) or isinstance(components, bool):
            raise _error("Unexpected number of color components {}".format(components))
        alternate = _entry(profile, 'Alternate')
        device = None
        if alternate is not None:
            try:
                candidate = resolve_colorspace(alternate, named, _depth + 1)
            except ImageConversionError:
                candidate = None
            if isinstance(candidate, LabSpace) and candidate.n == components:
                return candidate
            if isinstance(candidate, DeviceSpace) and candidate.n == components:
                device = candidate
        if device is None:
            device = DeviceSpace({1: 'L', 3: 'RGB', 4: 'CMYK'}[components], 'ICCBased')
        rng = _icc_range(profile, components)
        return RangedDeviceSpace(device, rng) if rng is not None else device
    if family == 'Indexed':
        if len(cs) < 4:
            raise _error("The Indexed colour space needs a base, hival and a lookup table")
        base = resolve_colorspace(cs[1], named, _depth + 1)
        if isinstance(base, IndexedSpace):
            raise _error("The Indexed colour space has an Indexed base")
        hival = cs[2]
        if isinstance(hival, float) and hival == int(hival):
            hival = int(hival)
        if isinstance(hival, bool) or not isinstance(hival, int) or not 0 <= hival <= 255:
            raise _error("The Indexed colour space has an invalid hival {!r}".format(hival))
        return IndexedSpace(base, hival, _lookup_bytes(cs[3]))
    if family in ('Separation', 'DeviceN'):
        if len(cs) < 4:
            raise _error("The {} colour space needs names, an alternate space and a tint transform"
                         .format(family))
        if family == 'Separation':
            count = 1
        else:
            names = cs[1]
            if not isinstance(names, (list, tuple)) or not names:
                raise _error("The DeviceN colour space has no colorant names")
            count = len(names)
            if count > MAX_COMPONENTS:
                raise _error("The DeviceN colour space has {} colorants, at most {} are supported".format(
                    count, MAX_COMPONENTS))
        alternate = resolve_colorspace(cs[2], named, _depth + 1)
        if isinstance(alternate, IndexedSpace):
            raise _error("The alternate space of {} cannot be Indexed".format(family))
        function = parse_function(cs[3])
        if function.n_in != count or function.n_out != alternate.n:
            raise _error("The tint transform has {} inputs and {} outputs, {} and {} expected".format(
                function.n_in, function.n_out, count, alternate.n))
        return TintSpace(family, count, alternate, function)
    if family == 'Pattern':
        raise _error("Images cannot use a Pattern colour space")
    raise _error("Unsupported colour space {!r}".format(family))


def decode_table(pairs):
    """ Per component lookup tables from a Decode array.

        The 8 bit value ``v`` of a component (stretched to 0..255 when it has fewer bits) maps to
        ``Dmin + v * (Dmax - Dmin) / 255`` (8.9.5.2), a float in the table of each component. """
    return [[lo + v * (hi - lo) / 255.0 for v in range(256)] for lo, hi in pairs]


def decoded_bytes_table(pairs):
    """ Per component tables 8 bit to 8 bit for a device space whose components are 0..1:
        the decoded value clipped to 0..1 and stretched to a byte """
    return [[_byte(lo + v * (hi - lo) / 255.0) for v in range(256)] for lo, hi in pairs]


def convert_to_rgb(space, samples, pairs):
    """ RGB bytes of 8 bit samples, ``space.n`` bytes per pixel, scaled to 0..255, with the
        decode array applied. Every distinct colour is converted once. """
    n = space.n
    tables = decode_table(pairs)
    cache = {}
    pieces = []
    count = len(samples) // n
    for start in range(0, count, _CHUNK_PIXELS):
        stop = min(count, start + _CHUNK_PIXELS)
        chunk = samples[start * n:stop * n]
        keys = list(zip(*[chunk[i::n] for i in range(n)]))
        if len(cache) > _MAX_CACHED_COLORS:
            cache.clear()
        for key in set(keys):
            if key not in cache:
                cache[key] = bytes(space.to_rgb([tables[i][v] for i, v in enumerate(key)]))
        pieces.append(b"".join(map(cache.__getitem__, keys)))
    return b"".join(pieces)
