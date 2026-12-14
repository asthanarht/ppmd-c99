"""In-process ARM64 baseline APIs; no Python codec packages or emulated timing."""
import ctypes
import shutil
from pathlib import Path


def baseline_directory(directory=None):
    executable = shutil.which("brotli")
    if directory:
        return Path(directory)
    if not executable:
        raise RuntimeError("brotli is not on PATH; supply --baseline-dir")
    return Path(executable).parent


class Brotli:
    def __init__(self, directory=None):
        root = baseline_directory(directory)
        self.encoder = ctypes.CDLL(str(root/"libbrotlienc.dll"))
        self.decoder = ctypes.CDLL(str(root/"libbrotlidec.dll"))
        function = self.encoder.BrotliEncoderMaxCompressedSize
        function.argtypes, function.restype = [ctypes.c_size_t], ctypes.c_size_t
        function = self.encoder.BrotliEncoderCompress
        function.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_size_t,
                             ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p]
        function.restype = ctypes.c_int
        function = self.decoder.BrotliDecoderDecompress
        function.argtypes = [ctypes.c_size_t, ctypes.c_void_p,
                             ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p]
        function.restype = ctypes.c_int
        self.encoder.BrotliEncoderVersion.restype = ctypes.c_uint32
        self.version = self.encoder.BrotliEncoderVersion()

    def compress(self, data):
        capacity = self.encoder.BrotliEncoderMaxCompressedSize(len(data))
        output = ctypes.create_string_buffer(capacity)
        written = ctypes.c_size_t(capacity)
        # Match the CLI's known-file-length window, not its stdin default.
        window = min(24, max(10, (len(data)+15).bit_length()))
        if not self.encoder.BrotliEncoderCompress(
                11, window, 0, len(data), data, ctypes.byref(written), output):
            raise RuntimeError("BrotliEncoderCompress failed")
        return ctypes.string_at(output, written.value)

    def decompress(self, data, size):
        output = ctypes.create_string_buffer(size)
        written = ctypes.c_size_t(size)
        status = self.decoder.BrotliDecoderDecompress(
            len(data), data, ctypes.byref(written), output)
        if status != 1 or written.value != size:
            raise RuntimeError(f"BrotliDecoderDecompress failed: {status}")
        return ctypes.string_at(output, written.value)


class Zstd:
    def __init__(self, directory=None):
        self.library = lib = ctypes.CDLL(str(baseline_directory(directory)/"libzstd.dll"))
        lib.ZSTD_createCCtx.argtypes, lib.ZSTD_createCCtx.restype = [], ctypes.c_void_p
        lib.ZSTD_freeCCtx.argtypes, lib.ZSTD_freeCCtx.restype = [ctypes.c_void_p], ctypes.c_size_t
        lib.ZSTD_CCtx_setParameter.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.ZSTD_CCtx_setParameter.restype = ctypes.c_size_t
        lib.ZSTD_compressBound.argtypes, lib.ZSTD_compressBound.restype = [ctypes.c_size_t], ctypes.c_size_t
        lib.ZSTD_compress2.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.c_void_p, ctypes.c_size_t]
        lib.ZSTD_compress2.restype = ctypes.c_size_t
        lib.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t,
                                       ctypes.c_void_p, ctypes.c_size_t]
        lib.ZSTD_decompress.restype = ctypes.c_size_t
        lib.ZSTD_isError.argtypes, lib.ZSTD_isError.restype = [ctypes.c_size_t], ctypes.c_uint
        lib.ZSTD_getErrorName.argtypes, lib.ZSTD_getErrorName.restype = [ctypes.c_size_t], ctypes.c_char_p
        lib.ZSTD_versionString.restype = ctypes.c_char_p
        self.version = lib.ZSTD_versionString().decode()

    def check(self, code):
        if self.library.ZSTD_isError(code):
            raise RuntimeError(self.library.ZSTD_getErrorName(code).decode())
        return code

    def compress(self, data):
        lib = self.library
        context = lib.ZSTD_createCCtx()
        if not context:
            raise MemoryError("ZSTD_createCCtx")
        try:
            self.check(lib.ZSTD_CCtx_setParameter(context, 100, 19))
            self.check(lib.ZSTD_CCtx_setParameter(context, 201, 1))
            capacity = lib.ZSTD_compressBound(len(data))
            output = ctypes.create_string_buffer(capacity)
            written = self.check(lib.ZSTD_compress2(context, output, capacity, data, len(data)))
            return ctypes.string_at(output, written)
        finally:
            self.check(lib.ZSTD_freeCCtx(context))

    def decompress(self, data, size):
        output = ctypes.create_string_buffer(size)
        written = self.check(self.library.ZSTD_decompress(output, size, data, len(data)))
        if written != size:
            raise RuntimeError("Zstd decoded length differs")
        return ctypes.string_at(output, written)
