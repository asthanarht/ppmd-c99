"""ctypes adapter for the dependency-free CTX2 C99 core."""
import argparse
import ctypes
import statistics
import struct
import time
from pathlib import Path


class NativeContext:
    def __init__(self, path=None):
        path = path or Path(__file__).parent/"native-benchmark"/"bin"/"context_native.dll"
        self.library = ctypes.CDLL(str(Path(path).resolve()))
        lib = self.library
        signature = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                     ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        for name in ("ctx_compress_block", "ctx_decompress_block"):
            function = getattr(lib, name)
            function.argtypes, function.restype = signature, ctypes.c_int
        lib.ctx_compress_bound.argtypes = [ctypes.c_size_t]
        lib.ctx_compress_bound.restype = ctypes.c_size_t
        lib.ctx_error_name.argtypes = [ctypes.c_int]
        lib.ctx_error_name.restype = ctypes.c_char_p

    def check(self, status):
        if status:
            message = self.library.ctx_error_name(status).decode()
            error = MemoryError if status == 4 else (BufferError if status == 3 else ValueError)
            raise error(message)

    def compress(self, data):
        capacity = self.library.ctx_compress_bound(len(data))
        if not capacity:
            raise ValueError("maximum input size is 1 MiB")
        output = ctypes.create_string_buffer(capacity)
        written = ctypes.c_size_t()
        self.check(self.library.ctx_compress_block(data, len(data), output, capacity,
                                                   ctypes.byref(written)))
        return ctypes.string_at(output, written.value)

    def decompress(self, data):
        if len(data) < 32:
            raise ValueError("truncated CTX2 header")
        size = struct.unpack_from("<Q", data, 8)[0]
        if size > 1 << 20:
            raise ValueError("output exceeds 1 MiB")
        output = ctypes.create_string_buffer(size)
        written = ctypes.c_size_t()
        self.check(self.library.ctx_decompress_block(data, len(data), output, size,
                                                     ctypes.byref(written)))
        return ctypes.string_at(output, written.value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--repeat", type=int, default=7)
    parser.add_argument("--reference", type=Path, help="frozen Python .bin to compare bit-for-bit")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    output = args.output or args.input.with_name(args.input.name+".native.bin")
    restored_path = output.with_name(output.name+".restored")
    if output.exists() or restored_path.exists():
        parser.error("output paths must be new")
    if args.input.stat().st_size > 1 << 20:
        parser.error("maximum input size is 1 MiB")
    original = args.input.read_bytes()
    codec = NativeContext(args.library)
    started = time.perf_counter()
    encoded = codec.compress(original)
    encode_ms = (time.perf_counter()-started)*1000
    with output.open("xb") as f:
        f.write(encoded)
    stored = output.read_bytes()
    if args.reference and stored != args.reference.read_bytes():
        raise AssertionError("native output differs from frozen Python archive")
    times = []
    for _ in range(args.repeat):
        started = time.perf_counter()
        decoded = codec.decompress(stored)
        times.append((time.perf_counter()-started)*1000)
        assert decoded == original, "round-trip mismatch"
    with restored_path.open("xb") as f:
        f.write(decoded)
    print(f"input_bytes={len(original)} bin_bytes={output.stat().st_size} "
          f"encode_ms={encode_ms:.3f} decode_ms={statistics.median(times):.3f} "
          f"roundtrip=OK")
    if args.reference:
        print("frozen_archive_bit_identical=YES")


if __name__ == "__main__":
    main()
