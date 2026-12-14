"""Frozen v1-context: order-4 byte contexts, no grammar and no raw mode.

python context_v1.py INPUT --output OUTPUT.bin
Python 3.11+, standard library only. At most 1 MiB per archive.
"""
import argparse
import binascii
import statistics
import struct
import time
from pathlib import Path

HEADER = struct.Struct("<4sBBHQQII")
MAGIC = b"CTX1"
ORDER, ALPHABET = 4, 256
MAX_INPUT, MAX_CONTEXTS, RESCALE = 1 << 20, 262144, 32768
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
        self.word &= (1 << self.width)-1

    def finish(self):
        return bytes(self.data)+(bytes([self.word << (8-self.width)]) if self.width else b"")


class BitReader:
    def __init__(self, data, bits):
        if len(data) != (bits+7)//8:
            raise ValueError("wrong bitstream length")
        if bits % 8 and data[-1] & ((1 << (8-bits % 8))-1):
            raise ValueError("nonzero bitstream padding")
        self.data, self.bits, self.pos = data, bits, 0

    def get(self, width):
        if self.pos+width > self.bits:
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
        self.high = self.low+width*end//total-1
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
        self.high = self.low+width*end//total-1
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
            self.code = 2*self.code+self.reader.get(1)


class ContextModel:
    def __init__(self):
        self.tables, self.history = {}, []

    def contexts(self):
        if len(self.tables)+ORDER+1 > MAX_CONTEXTS:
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
        self.history = (self.history+[symbol])[-ORDER:]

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
            choices = [s for s in range(ALPHABET) if s not in excluded]
            if not choices:
                raise ValueError("escape excludes entire alphabet")
            rank = choices.index(symbol) if encoding else coder.target(len(choices))
            if not 0 <= rank < len(choices):
                raise ValueError("invalid arithmetic state")
            symbol = choices[rank]
            coder.interval(rank, rank+1, len(choices))
        self.update(contexts, symbol)
        return symbol


def compress_with(data, model_class, magic):
    if len(data) > MAX_INPUT:
        raise ValueError("maximum input size is 1 MiB")
    coder, model = ArithmeticEncoder(), model_class()
    for symbol in data:
        model.process(coder, symbol)
    bits, payload = coder.finish()
    return HEADER.pack(magic, ORDER, 0, 0, len(data), len(data), bits,
                       binascii.crc32(data))+payload


def decompress_with(blob, model_class, magic, max_output=MAX_INPUT):
    if len(blob) < HEADER.size:
        raise ValueError("truncated header")
    tag, order, flags, reserved, n, tokens, bits, crc = HEADER.unpack_from(blob)
    if tag != magic or order != ORDER or flags or reserved:
        raise ValueError("unsupported context archive")
    if n > min(max_output, MAX_INPUT) or tokens != n:
        raise ValueError("invalid output dimensions")
    if bits < 34 or len(blob) != HEADER.size+(bits+7)//8:
        raise ValueError("invalid archive length")
    coded = blob[HEADER.size:]
    guard = BitReader(coded, bits)
    guard.pos = bits-32
    if guard.get(32):
        raise ValueError("nonzero arithmetic guard")
    coder, model = ArithmeticDecoder(coded, bits), model_class()
    result = bytes(model.process(coder) for _ in range(n))
    if binascii.crc32(result) != crc:
        raise ValueError("CRC32 mismatch")
    return result


def compress(data):
    return compress_with(data, ContextModel, MAGIC)


def decompress(blob, max_output=MAX_INPUT):
    return decompress_with(blob, ContextModel, MAGIC, max_output)


def cli(name, encode, decode):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    output = args.output or args.input.with_name(args.input.name+"."+name+".bin")
    restored_path = output.with_name(output.name+".restored")
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    for path in (output, restored_path):
        if path.exists() or path.resolve() == args.input.resolve():
            parser.error("output and restored paths must be new and distinct from input")
    if args.input.stat().st_size > MAX_INPUT:
        parser.error("maximum input size is 1 MiB")
    original = args.input.read_bytes()
    start = time.perf_counter()
    archive = encode(original)
    encode_ms = 1000*(time.perf_counter()-start)
    with output.open("xb") as f:
        f.write(archive)
    archive = output.read_bytes()
    durations = []
    for _ in range(args.repeat):
        start = time.perf_counter()
        restored = decode(archive)
        durations.append(1000*(time.perf_counter()-start))
        assert restored == original, "round-trip mismatch"
    with restored_path.open("xb") as f:
        f.write(restored)
    print(f"codec={name} input_bytes={len(original)} bin_bytes={output.stat().st_size} "
          f"encode_ms={encode_ms:.3f} decode_ms={statistics.median(durations):.3f} "
          f"repeats={args.repeat} roundtrip=OK")
    print(f"archive={output}")
    print(f"restored={restored_path}")


if __name__ == "__main__":
    cli("v1-context", compress, decompress)
