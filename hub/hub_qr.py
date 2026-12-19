"""A QR code for the iPhone app's pairing, drawn as SVG. Standard library only.

Byte mode, error correction level M, versions 1 to 6 (up to 106 bytes: `contexthub://pair?hub=<origin>&code=…&until=…`
fits with room to spare). The encoder follows ISO/IEC 18004: Reed-Solomon over GF(256) (0x11D), the finder, timing and
alignment patterns, the eight masks scored by the four penalty rules, the format bits with BCH(15,5). Versions 1 to 6
carry no version block. The test's oracle is Chrome's own decoder (BarcodeDetector), in access_browser_check.py.

    svg(text)          the code as an SVG document (dark on white, a quiet zone of four modules)
    matrix(text)       the modules, rows of True (dark) and False
    pair_url(origin, code=None, until=None)   what the phone's camera or the app's scanner opens
"""
from urllib.parse import quote

# version: (data codewords, error correction codewords per block, blocks), level M
_M = {1: (16, 10, 1), 2: (28, 16, 1), 3: (44, 26, 1), 4: (64, 18, 2), 5: (86, 24, 2), 6: (108, 16, 4)}
_CAPACITY = {v: d - 2 for v, (d, _, _) in _M.items()}  # bytes in byte mode: 4 bits of mode and 8 of count, then the data


class TooLong(ValueError):
    pass


# ── GF(256) and Reed-Solomon ──
def _mul(x: int, y: int) -> int:
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _divisor(degree: int) -> list:
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _mul(root, 0x02)
    return result


def _remainder(data: list, divisor: list) -> list:
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i, coef in enumerate(divisor):
            result[i] ^= _mul(coef, factor)
    return result


# ── the codewords ──
def _codewords(data: bytes):
    version = next((v for v in sorted(_M) if len(data) <= _CAPACITY[v]), None)
    if version is None:
        raise TooLong(f"{len(data)} bytes is more than a version 6 code holds ({_CAPACITY[6]}).")
    total_data, ec_len, blocks = _M[version]
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in range(7, -1, -1)]
    for byte in data:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    room = total_data * 8
    bits += [0] * min(4, room - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < total_data:
        words.append(pad)
        pad ^= 0xEC ^ 0x11
    size = total_data // blocks  # every block is the same length for level M, versions 1 to 6
    divisor = _divisor(ec_len)
    parts = [words[i * size:(i + 1) * size] for i in range(blocks)]
    ecc = [_remainder(p, divisor) for p in parts]
    out = [p[i] for i in range(size) for p in parts] + [e[i] for i in range(ec_len) for e in ecc]
    return version, out


# ── the matrix ──
class _Grid:
    def __init__(self, version):
        self.version = version
        self.size = version * 4 + 17
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]

    def put(self, x, y, dark):
        self.dark[y][x] = dark
        self.fixed[y][x] = True

    def patterns(self):
        n = self.size
        for i in range(n):
            self.put(6, i, i % 2 == 0)
            self.put(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        self.put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        if self.version >= 2:
            c = n - 7
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    self.put(c + dx, c + dy, max(abs(dx), abs(dy)) != 1)
        self.format(0)

    def format(self, mask):
        data = (0 << 3) | mask  # level M's two bits are 00
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412
        bit = lambda i: (bits >> i) & 1 == 1
        n = self.size
        for i in range(6):
            self.put(8, i, bit(i))
        self.put(8, 7, bit(6))
        self.put(8, 8, bit(7))
        self.put(7, 8, bit(8))
        for i in range(9, 15):
            self.put(14 - i, 8, bit(i))
        for i in range(8):
            self.put(n - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.put(8, n - 15 + i, bit(i))
        self.put(8, n - 8, True)  # the dark module

    def place(self, words):
        n, i, total = self.size, 0, len(words) * 8
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = n - 1 - vert if upward else vert
                    if not self.fixed[y][x] and i < total:
                        self.dark[y][x] = (words[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def masked(self, mask):
        test = (lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
                lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
                lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)[mask]
        n = self.size
        out = [row[:] for row in self.dark]
        for y in range(n):
            for x in range(n):
                if not self.fixed[y][x] and test(x, y):
                    out[y][x] = not out[y][x]
        return out


def _penalty(m) -> int:
    n, score = len(m), 0
    lines = [row for row in m] + [[m[y][x] for y in range(n)] for x in range(n)]
    finder_a = [True, False, True, True, True, False, True, False, False, False, False]
    finder_b = finder_a[::-1]
    for line in lines:
        run, last = 0, None
        for v in line:
            if v == last:
                run += 1
            else:
                if run >= 5:
                    score += 3 + run - 5
                run, last = 1, v
        if run >= 5:
            score += 3 + run - 5
        padded = [False] * 4 + list(line) + [False] * 4
        for i in range(len(padded) - 10):
            window = padded[i:i + 11]
            if window == finder_a or window == finder_b:
                score += 40
    for y in range(n - 1):
        for x in range(n - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    dark = sum(v for row in m for v in row)
    total = n * n
    k = (abs(dark * 20 - total * 10) + total - 1) // total - 1
    return score + max(0, k) * 10


def matrix(text) -> list:
    data = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    version, words = _codewords(data)
    grid = _Grid(version)
    grid.patterns()
    grid.place(words)
    best = None
    for mask in range(8):
        grid.format(mask)
        m = grid.masked(mask)
        score = _penalty(m)
        if best is None or score < best[0]:
            best = (score, mask)
    grid.format(best[1])
    return grid.masked(best[1])


def svg(text, quiet: int = 4) -> str:
    m = matrix(text)
    n = len(m) + 2 * quiet
    path = "".join(f"M{x + quiet} {y + quiet}h1v1h-1z" for y, row in enumerate(m) for x, v in enumerate(row) if v)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<rect width="{n}" height="{n}" fill="#fff"/><path fill="#000" d="{path}"/></svg>')


def pair_url(origin: str, code: str = None, until: float = None) -> str:
    """contexthub://pair?hub=<origin, url-encoded>[&code=<6 digits>&until=<epoch>] (api.md §2.5)."""
    url = f"contexthub://pair?hub={quote(str(origin or ''), safe='')}"
    if code:
        url += f"&code={code}&until={int(until or 0)}"
    return url
