"""Thin Python adapter to the independent, frozen CTX1 C99 library."""
from pathlib import Path

from native_context import NativeContext


class NativeV1(NativeContext):
    def __init__(self, path=None):
        super().__init__(path or Path(__file__).parent/"prose-benchmark"/"bin"/"context_v1.dll")

    def decompress(self, data):
        if len(data) < 32:
            raise ValueError("truncated CTX1 header")
        return super().decompress(data)
