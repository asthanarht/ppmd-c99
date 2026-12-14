"""KIC1 research codec, Python 3.11+. Run without arguments for the ablation."""
import argparse
import io
import random
import re
import struct
from pathlib import Path

MAGIC = b"KIC1"
B, R, K, S, G = 262144, 1024, 12, 256, 32
FRAME = struct.Struct("<BII")
START = re.compile(rb'["0-9-]')
STRING = re.compile(rb'"(?:[^"\\]++|\\[\s\S])*+"')
NUMBER = re.compile(rb'-?[0-9]++(?:\.[0-9]++)?(?:[eE][+-]?[0-9]++)?')
MIN, MAX = -(1 << 63), (1 << 63) - 1


def slots(line):
    literals, values = [], []
    pos = end = 0
    while m := START.search(line, pos):
        i = m.start()
        if line[i] == 34:
            s = STRING.match(line, i)
            if not s:
                return None
            pos = s.end()
            continue
        n = NUMBER.match(line, i)
        if not n:
            pos = i + 1
            continue
        pos = n.end()
        if pos - i > 20:
            continue
        t = n.group()
        if b"." in t or b"e" in t.lower():
            continue
        x = int(t)
        if MIN <= x <= MAX and str(x).encode() == t:
            if len(values) == K:
                return None
            literals.append(line[end:i])
            values.append(x)
            end = pos
    return (literals + [line[end:]], values) if values else None


def packed(xs):
    out = bytearray()
    for start in range(0, len(xs), G):
        z = [2*x if x >= 0 else -2*x-1 for x in xs[start:start+G]]
        w = max(z).bit_length()
        word = 0
        for x in reversed(z):
            word = (word << w) | x
        out.append(w)
        out.extend(word.to_bytes((w*len(z)+7)//8, "little"))
    return out


def blocks(src):
    lines, size = [], 0
    while line := src.readline(B):
        if len(lines) == R or size + len(line) > B:
            yield lines
            lines, size = [], 0
        lines.append(line)
        size += len(line)
    if lines:
        yield lines


def frame(lines, policy):
    raw = b"".join(lines)
    best = raw
    rows = []
    for line in lines:
        part = slots(line)
        if not part or (rows and part[0] != stencil):
            return FRAME.pack(0, len(raw), len(raw)) + raw
        stencil, row = part
        rows.append(row)
    r, k = len(rows), len(rows[0])
    literals = b"".join(struct.pack("<I", len(s)) + s for s in stencil)
    cols = list(zip(*rows))
    for key in range(min(k, 4)):
        cache = [None] * S
        ds = []
        for row in rows:
            tag = row[key]
            old = cache[tag % S]
            ds.append([x-y for x, y in zip(row, old)] if old and old[key] == tag else row)
            cache[tag % S] = row
        dc = list(zip(*ds))
        selectors, body = bytearray(), bytearray()
        for j, xs in enumerate(cols):
            candidates = [(0, packed(xs))]
            if j != key:
                if policy in ("temporal", "no_lift", "full"):
                    candidates.append((1, packed(dc[j])))
                for i in range(j):
                    if i == key:
                        continue
                    if policy in ("levels", "no_lift", "full"):
                        candidates.append((2+i, packed([x-y for x, y in zip(xs, cols[i])])))
                    if policy == "full":
                        candidates.append((2+k+i, packed([x-y for x, y in zip(dc[j], dc[i])])))
            sel, payload = min(candidates, key=lambda p: len(p[1]))
            selectors.append(sel)
            body.extend(payload)
        model = struct.pack("<HBB", r, k, key) + selectors + literals + body
        if len(model) < len(best):
            best = model
    return FRAME.pack(int(best is not raw), len(raw), len(best)) + best


def encode(src, dst, policy="full"):
    if policy not in ("structure", "levels", "temporal", "no_lift", "full"):
        raise ValueError("unknown model policy")
    dst.write(MAGIC)
    for lines in blocks(src):
        dst.write(frame(lines, policy))
    dst.write(b"\xff")


def take(src, n):
    data = src.read(n)
    if len(data) != n:
        raise ValueError("truncated KIC1 stream")
    return data


def unpacked(src, r):
    out = []
    while len(out) < r:
        m = min(G, r-len(out))
        w = take(src, 1)[0]
        if w > 66:
            raise ValueError("residual width exceeds 66")
        word = int.from_bytes(take(src, (w*m+7)//8), "little")
        mask = (1 << w)-1
        for _ in range(m):
            z = word & mask
            out.append((z >> 1) ^ -(z & 1))
            word >>= w
        if word:
            raise ValueError("nonzero group padding")
    return out


def restore(payload, n):
    src = io.BytesIO(payload)
    r, k, key = struct.unpack("<HBB", take(src, 4))
    if not (1 <= r <= R and 1 <= k <= K and key < min(k, 4)):
        raise ValueError("bad model dimensions")
    sel = take(src, k)
    for j, s in enumerate(sel):
        if j == key and s != 0:
            raise ValueError("key is not absolute")
        if s > 1:
            i = s-2 if s < 2+k else s-2-k
            if not (0 <= i < j and i != key):
                raise ValueError("invalid predictor parent")
    literals = [take(src, int.from_bytes(take(src, 4), "little")) for _ in range(k+1)]
    if r*(sum(map(len, literals))+k) > n:
        raise ValueError("stencil exceeds declared output length")
    cols = [unpacked(src, r) for _ in range(k)]
    if src.read(1):
        raise ValueError("trailing model bytes")
    cache, out = [None]*S, bytearray()
    for residual in zip(*cols):
        tag = residual[key]
        old = cache[tag % S]
        base = old if old and old[key] == tag else (0,)*k
        row, delta = [], []
        for j, (s, x) in enumerate(zip(sel, residual)):
            if s == 1:
                x += base[j]
            elif 2 <= s < 2+k:
                x += row[s-2]
            elif s >= 2+k:
                x += base[j] + delta[s-2-k]
            if not MIN <= x <= MAX:
                raise ValueError("reconstructed integer out of range")
            row.append(x)
            delta.append(x-base[j])
            out.extend(literals[j])
            out.extend(str(x).encode())
        out.extend(literals[-1])
        cache[tag % S] = row
        if len(out) > n:
            raise ValueError("reconstructed block too long")
    return out


def decode(src, dst):
    if take(src, 4) != MAGIC:
        raise ValueError("bad KIC1 magic")
    while (mode := take(src, 1)[0]) != 255:
        n, p = struct.unpack("<II", take(src, 8))
        if not 1 <= p <= n <= B or mode not in (0, 1) or (mode == 0 and n != p):
            raise ValueError("bad block frame")
        data = take(src, p)
        result = restore(data, n) if mode else data
        if len(result) != n:
            raise ValueError("wrong block output length")
        dst.write(result)
    if src.read(1):
        raise ValueError("trailing KIC1 bytes")


def sample(control=False, n=4096):
    rng = random.Random(2027)
    order = [rng.randrange(32) for _ in range(n)]
    state = [[rng.randrange(1 << 46, 1 << 47) for _ in range(4)] for _ in range(32)]
    steps = [[[] for _ in range(4)] for _ in state]
    for key in order:
        u = rng.randrange(1 << 21)
        for j in range(4):
            e = rng.choice((-1, 1)) if j and rng.randrange(16) == 0 else 0
            steps[key][j].append(u+e)
    if control:
        for group in steps:
            for col in group[1:]:
                rng.shuffle(col)
    pos, out = [0]*32, bytearray()
    for key in order:
        for j in range(4):
            state[key][j] += steps[key][j][pos[key]]
        pos[key] += 1
        out.extend(b'{"device":%d,"accepted":%d,"acked":%d,"persisted":%d,"mirrored":%d}\n'
                   % (key, *state[key]))
    return bytes(out)


def fixture(name):
    if name == "opaque":
        rng = random.Random(2027)
        return b"".join(b'{"trace":"%032x","message":"request finished","status":200}\n'
                        % rng.getrandbits(128) for _ in range(4096))
    return sample(name == "shuffled")


def measure(data):
    sizes = []
    for policy in ("structure", "levels", "temporal", "no_lift", "full"):
        c, restored = io.BytesIO(), io.BytesIO()
        encode(io.BytesIO(data), c, policy)
        c.seek(0)
        decode(c, restored)
        if data != restored.getvalue():
            raise AssertionError(f"{policy}: round-trip mismatch")
        sizes.append(len(c.getvalue()))
    return sizes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="cmd")
    for cmd in ("pack", "unpack"):
        sub = subs.add_parser(cmd)
        sub.add_argument("input", type=Path)
        sub.add_argument("output", type=Path)
    sub = subs.add_parser("sample")
    sub.add_argument("kind", choices=("coupled", "shuffled", "opaque"))
    sub.add_argument("output", type=Path)
    sub = subs.add_parser("bench")
    sub.add_argument("input", type=Path, nargs="?")
    args = parser.parse_args()
    if args.cmd in ("pack", "unpack"):
        with args.input.open("rb") as src, args.output.open("xb") as dst:
            (encode if args.cmd == "pack" else decode)(src, dst)
    elif args.cmd == "sample":
        with args.output.open("xb") as dst:
            dst.write(fixture(args.kind))
    else:
        if getattr(args, "input", None):
            cases = [(args.input.name, args.input.read_bytes())]
        else:
            cases = [(name, fixture(name)) for name in ("coupled", "shuffled", "opaque")]
        print("input raw_bytes structure levels temporal no_lift full full_bits_per_input_byte")
        for name, data in cases:
            sizes = measure(data)
            bpb = f"{8*sizes[-1]/len(data):.4f}" if data else "n/a"
            print(name, len(data), *sizes, bpb)


if __name__ == "__main__":
    main()
