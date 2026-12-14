"""v2-context: v1 with faster aging only for ambiguous context distributions.

The only model change is the count-rescaling threshold:
32768 for one-symbol tables; max(64, 4*distinct_symbols) otherwise.
No new contexts, counters, grammar, probability tables, or raw mode.
"""
import context_v1 as v1

MAGIC = b"CTX2"


class ContextModel(v1.ContextModel):
    def update(self, contexts, symbol):
        for key in contexts:
            table, total = self.tables.get(key, ({}, 0))
            table[symbol] = table.get(symbol, 0)+1
            total += 1
            distinct = len(table)
            threshold = v1.RESCALE if distinct == 1 else max(64, 4*distinct)
            if total >= threshold:
                table = {s: (v+1)//2 for s, v in table.items()}
                total = sum(table.values())
            self.tables[key] = table, total
        self.history = (self.history+[symbol])[-v1.ORDER:]


def compress(data):
    return v1.compress_with(data, ContextModel, MAGIC)


def decompress(blob, max_output=v1.MAX_INPUT):
    return v1.decompress_with(blob, ContextModel, MAGIC, max_output)


if __name__ == "__main__":
    v1.cli("v2-context", compress, decompress)
