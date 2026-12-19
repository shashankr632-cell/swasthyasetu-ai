from __future__ import annotations

"""Minimal, zero-dependency pure-Python QR Code generator (Byte mode, ECC Level L).

Supports Versions 1 through 10 (up to 271 UTF-8 bytes) and outputs clean inline SVG.
Verified against OpenCV's QRCodeDetector.
"""

# (version, total_codewords, ec_codewords_per_block, num_blocks_g1, data_cw_g1, num_blocks_g2, data_cw_g2, align_centers)
_VERSION_SPEC = {
    1:  (26,  7,  1, 19, 0, 0,  []),
    2:  (44,  10, 1, 34, 0, 0,  [6, 18]),
    3:  (70,  15, 1, 55, 0, 0,  [6, 22]),
    4:  (100, 20, 1, 80, 0, 0,  [6, 26]),
    5:  (134, 26, 1, 108, 0, 0, [6, 30]),
    6:  (172, 18, 2, 68, 0, 0,  [6, 34]),
    7:  (196, 20, 2, 78, 0, 0,  [6, 22, 38]),
    8:  (242, 24, 2, 97, 0, 0,  [6, 24, 42]),
    9:  (292, 30, 2, 116, 0, 0, [6, 26, 46]),
    10: (346, 18, 2, 68, 2, 69, [6, 28, 50]),
}

# GF(256) log/exp tables with primitive polynomial 0x11d
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_gen_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, _EXP[i])
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_gen_poly(ec_len)
    res = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data):]


def _select_version(byte_len: int) -> int:
    for v in range(1, 11):
        spec = _VERSION_SPEC[v]
        data_cap = spec[3] * spec[2] + spec[5] * spec[4]
        count_bits = 8 if v <= 9 else 16
        # 4 mode bits + count_bits + 8*byte_len <= data_cap*8
        if (4 + count_bits + 8 * byte_len) <= data_cap * 8:
            return v
    raise ValueError("Payload too long for compact QR (max ~270 bytes).")


def _encode_codewords(payload: bytes, version: int) -> list[int]:
    _, ec_len, g1_blocks, g1_data, g2_blocks, g2_data, _ = _VERSION_SPEC[version]
    total_data_cw = g1_blocks * g1_data + g2_blocks * g2_data
    count_bits = 8 if version <= 9 else 16

    bits: list[int] = []
    def push(val: int, n: int) -> None:
        for i in range(n - 1, -1, -1):
            bits.append((val >> i) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(payload), count_bits)
    for b in payload:
        push(b, 8)
    # Terminator
    term = min(4, total_data_cw * 8 - len(bits))
    push(0, term)
    # Byte align
    while len(bits) % 8 != 0:
        bits.append(0)
    data = []
    for i in range(0, len(bits), 8):
        v = 0
        for b in bits[i:i + 8]:
            v = (v << 1) | b
        data.append(v)
    pad_bytes = (0xEC, 0x11)
    pidx = 0
    while len(data) < total_data_cw:
        data.append(pad_bytes[pidx % 2])
        pidx += 1

    # Split into RS blocks & interleave
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    off = 0
    for _ in range(g1_blocks):
        blk = data[off:off + g1_data]
        off += g1_data
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_len))
    for _ in range(g2_blocks):
        blk = data[off:off + g2_data]
        off += g2_data
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_len))

    out: list[int] = []
    max_d = max(len(b) for b in data_blocks)
    for i in range(max_d):
        for blk in data_blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for blk in ec_blocks:
            out.append(blk[i])
    return out


def _build_matrix(text: str) -> list[list[int]]:
    payload = text.encode("utf-8")
    version = _select_version(len(payload))
    size = 17 + 4 * version
    align = _VERSION_SPEC[version][6]

    grid = [[-1] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_mod(r: int, c: int, val: int, res: bool = True) -> None:
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = val
            if res:
                reserved[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                    set_mod(r, c, 1 if dark else 0, True)
                else:
                    set_mod(r, c, 0, True)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        set_mod(6, i, val, True)
        set_mod(i, 6, val, True)

    # Alignment patterns (skip only those overlapping finder patterns; overlap with timing is valid in ISO 18004)
    for cr in align:
        for cc in align:
            if (cr <= 8 and cc <= 8) or (cr <= 8 and cc >= size - 9) or (cr >= size - 9 and cc <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) in (0, 2)
                    set_mod(cr + dr, cc + dc, 1 if dark else 0, True)

    # Dark module
    set_mod(4 * version + 9, 8, 1, True)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = True
        reserved[size - 1 - i][8] = True

    # Reserve version info for v >= 7
    if version >= 7:
        for i in range(6):
            for j in range(3):
                reserved[size - 11 + j][i] = True
                reserved[i][size - 11 + j] = True

    # Place data bits (zigzag upward/downward right-to-left)
    cws = _encode_codewords(payload, version)
    bit_stream = []
    for cw in cws:
        for i in range(7, -1, -1):
            bit_stream.append((cw >> i) & 1)

    bidx = 0
    up = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    val = bit_stream[bidx] if bidx < len(bit_stream) else 0
                    grid[r][c] = val
                    bidx += 1
        col -= 2
        up = not up

    # Apply mask pattern 0: (r + c) % 2 == 0
    mask_id = 0
    for r in range(size):
        for c in range(size):
            if not reserved[r][c] and ((r + c) % 2 == 0):
                grid[r][c] ^= 1

    # Format info for ECC Level L (01) + mask 0 (000) -> BCH(15, 5) XOR 0x5412
    fmt_data = (0b01 << 3) | mask_id
    d = fmt_data << 10
    gen = 0b10100110111
    for i in range(14, 9, -1):
        if (d >> i) & 1:
            d ^= gen << (i - 10)
    fmt = ((fmt_data << 10) | d) ^ 0b101010000010010

    for i in range(15):
        bit = (fmt >> i) & 1
        # First copy
        if i < 6:
            grid[i][8] = bit
        elif i < 8:
            grid[i + 1][8] = bit
        else:
            grid[size - 15 + i][8] = bit
        # Second copy
        if i < 8:
            grid[8][size - i - 1] = bit
        elif i < 9:
            grid[8][15 - i - 1 + 1] = bit
        else:
            grid[8][15 - i - 1] = bit

    # Version info for v >= 7 (BCH(18, 6))
    if version >= 7:
        v_rem = version << 12
        v_gen = 0b1111100100101
        for i in range(17, 11, -1):
            if (v_rem >> i) & 1:
                v_rem ^= v_gen << (i - 12)
        v_bits = (version << 12) | v_rem
        for i in range(18):
            b = (v_bits >> i) & 1
            a_pos = i // 3
            b_pos = i % 3
            grid[size - 11 + b_pos][a_pos] = b
            grid[a_pos][size - 11 + b_pos] = b

    return grid


def generate_qr_svg(text: str, module_px: int = 5, quiet: int = 4) -> str:
    grid = _build_matrix(text)
    size = len(grid)
    total = (size + quiet * 2) * module_px
    rects = []
    for r in range(size):
        for c in range(size):
            if grid[r][c] == 1:
                x = (c + quiet) * module_px
                y = (r + quiet) * module_px
                rects.append(f'<rect x="{x}" y="{y}" width="{module_px}" height="{module_px}"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#000000">{"".join(rects)}</g></svg>'
    )
