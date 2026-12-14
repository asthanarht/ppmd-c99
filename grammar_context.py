"""GCX1: bounded Re-Pair + integer PPM-D-style context coding, Python 3.11+.

Run: python grammar_context.py INPUT [--output ARCHIVE.bin] [--rules 64] [--order 4]
No third-party packages, external dictionaries, or compression libraries.
"""
import argparse
import binascii
import collections
import statistics
import struct
import time
from pathlib import Path

HEADER = struct.Struct("<4sBBHQQII")
MAGIC = b"GCX1"
MAX_INPUT = 1 << 20
MAX_RULES = 1024
MAX_ORDER = 6
MAX_CONTEXTS = 262144
RESCALE = 32768
FULL, HALF, QUARTER = 1 << 32, 1 << 31, 1 << 30


class BitWriter:
    def __init__(self):
        self.data = bytearray()
        self.word = self.width = self.bits = 0

    def put(self, value, width):
        self.word = (self.word << width) | value
        self.width += width
        self.bits += width
        while self.width >= 8:
            self.width -= 8
            self.data.append((self.word >> self.width) & 255)
        self.word &= (1 << self.width) - 1

    def finish(self):
        return bytes(self.data) + (bytes([self.word << (8-self.width)]) if self.width else b"")


class BitReader:
    def __init__(self, data, bits):
        if len(data) != (bits+7)//8:
            raise ValueError("wrong bitstream length")
        if bits % 8 and data[-1] & ((1 << (8-bits % 8))-1):
            raise ValueError("nonzero bitstream padding")
        self.data, self.bits, self.pos = data, bits, 0

    def get(self, width):
        if self.pos + width > self.bits:
            raise ValueError("truncated bitstream")
        value = 0
        while width:
            byte, offset = divmod(self.pos, 8)
            n = min(width, 8-offset)
            value = (value << n) | ((self.data[byte] >> (8-offset-n)) & ((1 << n)-1))
            self.pos += n
            width -= n
        return value


class ArithmeticEncoder:
    def __init__(self):
        self.low, self.high, self.pending = 0, FULL-1, 0
        self.writer = BitWriter()

    def emit(self, bit):
        self.writer.put(bit, 1)
        if self.pending:
            self.writer.put(((1 << self.pending)-1) if not bit else 0, self.pending)
            self.pending = 0

    def interval(self, start, end, total):
        width = self.high-self.low+1
        self.high = self.low + width*end//total - 1
        self.low += width*start//total
        while True:
            if self.high < HALF:
                self.emit(0)
            elif self.low >= HALF:
                self.emit(1)
                self.low -= HALF
                self.high -= HALF
            elif self.low >= QUARTER and self.high < 3*QUARTER:
                self.pending += 1
                self.low -= QUARTER
                self.high -= QUARTER
            else:
                break
            self.low *= 2
            self.high = 2*self.high+1

    def finish(self):
        self.pending += 1
        self.emit(int(self.low >= QUARTER))
        self.writer.put(0, 32)
        return self.writer.bits, self.writer.finish()


class ArithmeticDecoder:
    def __init__(self, data, bits):
        self.reader = BitReader(data, bits)
        self.code = self.reader.get(32)
        self.low, self.high = 0, FULL-1

    def target(self, total):
        return ((self.code-self.low+1)*total-1)//(self.high-self.low+1)

    def interval(self, start, end, total):
        width = self.high-self.low+1
        self.high = self.low + width*end//total - 1
        self.low += width*start//total
        while True:
            if self.high < HALF:
                pass
            elif self.low >= HALF:
                self.low -= HALF
                self.high -= HALF
                self.code -= HALF
            elif self.low >= QUARTER and self.high < 3*QUARTER:
                self.low -= QUARTER
                self.high -= QUARTER
                self.code -= QUARTER
            else:
                break
            self.low *= 2
            self.high = 2*self.high+1
            self.code = 2*self.code + self.reader.get(1)


def induce(data, limit):
    seq, rules = list(data), []
    for _ in range(limit):
        counts = collections.Counter(zip(seq, seq[1:]))
        if not counts:
            break
        pair, frequency = min(counts.items(), key=lambda p: (-p[1], p[0]))
        if frequency < 3:
            break
        replaced, i, uses = [], 0, 0
        symbol = 256+len(rules)
        while i < len(seq):
            if i+1 < len(seq) and seq[i] == pair[0] and seq[i+1] == pair[1]:
                replaced.append(symbol)
                i += 2
                uses += 1
            else:
                replaced.append(seq[i])
                i += 1
        if uses < 3:
            break
        rules.append(pair)
        seq = replaced
    return rules, seq


class ContextModel:
    def __init__(self, alphabet, order):
        self.alphabet, self.order = alphabet, order
        self.tables, self.history = {}, []

    def contexts(self):
        if len(self.tables) + self.order+1 > MAX_CONTEXTS:
            self.tables.clear()
        h = self.history
        return [tuple(h[-n:]) if n else () for n in range(len(h), -1, -1)]

    def update(self, contexts, symbol):
        for key in contexts:
            table, total = self.tables.get(key, ({}, 0))
            table[symbol] = table.get(symbol, 0)+1
            total += 1
            if total >= RESCALE:
                table = {s: (v+1)//2 for s, v in table.items()}
                total = sum(table.values())
            self.tables[key] = table, total
        if self.order:
            self.history = (self.history+[symbol])[-self.order:]

    def process(self, coder, symbol=None):
        encoding = symbol is not None
        contexts, excluded = self.contexts(), set()
        found = False
        for key in contexts:
            if key not in self.tables:
                continue
            table = self.tables[key][0]
            entries = [(s, 2*c-1) for s, c in table.items() if s not in excluded]
            if not entries:
                continue
            mass = sum(c for _, c in entries)
            total = mass+len(entries)
            target = None if encoding else coder.target(total)
            start = 0
            for s, count in entries:
                if (encoding and s == symbol) or (not encoding and target < start+count):
                    coder.interval(start, start+count, total)
                    symbol, found = s, True
                    break
                start += count
            if found:
                break
            coder.interval(mass, total, total)
            excluded.update(table)
        if not found:
            choices = [s for s in range(self.alphabet) if s not in excluded]
            if not choices:
                raise ValueError("escape excludes entire alphabet")
            rank = choices.index(symbol) if encoding else coder.target(len(choices))
            if not 0 <= rank < len(choices):
                raise ValueError("invalid arithmetic state")
            symbol = choices[rank]
            coder.interval(rank, rank+1, len(choices))
        self.update(contexts, symbol)
        return symbol


def grammar_bits(count):
    return 2*sum((255+i).bit_length() for i in range(count))


def compress(data, rule_limit=64, order=4):
    if len(data) > MAX_INPUT:
        raise ValueError("research format supports at most 1 MiB per archive")
    if not 0 <= rule_limit <= MAX_RULES or not 0 <= order <= MAX_ORDER:
        raise ValueError("invalid rules or context order")
    rules, seq = induce(data, rule_limit)
    bits = BitWriter()
    for i, pair in enumerate(rules):
        width = (255+i).bit_length()
        for symbol in pair:
            bits.put(symbol, width)
    coder = ArithmeticEncoder()
    model = ContextModel(256+len(rules), order)
    for symbol in seq:
        model.process(coder, symbol)
    count, payload = coder.finish()
    header = HEADER.pack(MAGIC, order, 0, len(rules), len(data), len(seq),
                         count, binascii.crc32(data))
    return header + bits.finish() + payload


def decompress(blob, max_output=MAX_INPUT):
    if len(blob) < HEADER.size:
        raise ValueError("truncated header")
    magic, order, flags, r, n, tokens, bits, checksum = HEADER.unpack_from(blob)
    if magic != MAGIC or flags or order > MAX_ORDER or r > MAX_RULES:
        raise ValueError("unsupported GCX1 header")
    if n > min(max_output, MAX_INPUT) or tokens > n or bool(tokens) != bool(n):
        raise ValueError("invalid output dimensions")
    g = grammar_bits(r)
    offset = HEADER.size+(g+7)//8
    if bits < 34 or len(blob) != offset+(bits+7)//8:
        raise ValueError("invalid archive length")
    reader = BitReader(blob[HEADER.size:offset], g)
    rules, lengths = [], [1]*256
    for i in range(r):
        width = (255+i).bit_length()
        left, right = reader.get(width), reader.get(width)
        if max(left, right) >= 256+i:
            raise ValueError("forward grammar reference")
        length = lengths[left]+lengths[right]
        if length > n:
            raise ValueError("rule expansion exceeds output limit")
        rules.append((left, right))
        lengths.append(length)
    if r and not n:
        raise ValueError("grammar on empty input")
    coded = blob[offset:]
    guard = BitReader(coded, bits)
    guard.pos = bits-32
    if guard.get(32):
        raise ValueError("nonzero arithmetic guard")
    coder = ArithmeticDecoder(coded, bits)
    model = ContextModel(256+r, order)
    result = bytearray()
    for _ in range(tokens):
        symbol = model.process(coder)
        if len(result)+lengths[symbol] > n:
            raise ValueError("expanded output overrun")
        stack = [symbol]
        while stack:
            s = stack.pop()
            if s < 256:
                result.append(s)
            else:
                left, right = rules[s-256]
                stack.extend((right, left))
    if len(result) != n or binascii.crc32(result) != checksum:
        raise ValueError("decoded length or CRC32 mismatch")
    return bytes(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--rules", type=int, default=64)
    parser.add_argument("--order", type=int, default=4)
    parser.add_argument("--repeat", type=int, default=3, help="decode repetitions, median reported")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    output = args.output or args.input.with_name(args.input.name+".gcx.bin")
    restored_path = output.with_name(output.name+".restored")
    if output.resolve() == args.input.resolve() or output.exists():
        parser.error("output must be a new path distinct from input")
    if restored_path.resolve() == args.input.resolve() or restored_path.exists():
        parser.error("restored output must be a new path distinct from input")
    if args.input.stat().st_size > MAX_INPUT:
        parser.error("maximum input size is 1 MiB")
    original = args.input.read_bytes()
    t = time.perf_counter()
    blob = compress(original, args.rules, args.order)
    encode_ms = (time.perf_counter()-t)*1000
    with output.open("xb") as dst:
        dst.write(blob)
    stored = output.read_bytes()
    times = []
    for _ in range(args.repeat):
        t = time.perf_counter()
        restored = decompress(stored)
        times.append((time.perf_counter()-t)*1000)
        assert original == restored, "round-trip mismatch"
    with restored_path.open("xb") as dst:
        dst.write(restored)
    _, _, _, r, _, token_count, bits, _ = HEADER.unpack_from(stored)
    print(f"input_bytes={len(original)} rules={r} tokens={token_count}")
    print(f"header_bytes={HEADER.size} grammar_bits={grammar_bits(r)} "
          f"grammar_bytes={(grammar_bits(r)+7)//8} coded_bits={bits} coded_bytes={(bits+7)//8}")
    print(f"bin_bytes={output.stat().st_size} encode_ms={encode_ms:.3f} "
          f"decode_ms={statistics.median(times):.3f} repeats={args.repeat} roundtrip=OK")
    print(f"archive={output}")
    print(f"restored={restored_path}")


if __name__ == "__main__":
    main()
