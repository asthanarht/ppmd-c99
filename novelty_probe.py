"""Observe the frozen model's method-D interval without changing its settings."""
from context_v1 import ArithmeticEncoder, ContextModel, compress
from native_context import NativeContext


class TracedEncoder(ArithmeticEncoder):
    intervals = None

    def interval(self, start, end, total):
        if self.intervals is not None:
            self.intervals.append((start, end, total))
        super().interval(start, end, total)


prefix = b"the c|the c|the c|the d|the "
model, coder = ContextModel(), TracedEncoder()
for symbol in prefix:
    model.process(coder, symbol)
key = tuple(b"the ")
print(f"before_history={bytes(model.history)!r}")
print(f"before_counts={dict((chr(s), n) for s, n in model.tables[key][0].items())}")
coder.intervals = []
model.process(coder, ord("c"))
print(f"during_intervals={coder.intervals}")
print(f"after_counts={dict((chr(s), n) for s, n in model.tables[key][0].items())}")
print(f"after_history={bytes(model.history)!r}")
native = NativeContext(r"scaling-benchmark\bin\scaling-core.dll")
identical = native.compress(prefix + b"c") == compress(prefix + b"c")
assert identical
print(f"python_native_identical={identical}")
