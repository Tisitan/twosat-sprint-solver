import gc
import os
import sys


# Store -v as 3200 + v. This is one extra bit (32) in the hundreds
# digit pair, and makes every graph and state index nonnegative.
OFFSET = 3200


def _parse_ints(raw):
    # Decode a block at a time with one byte per digit in a Python int.
    # Keep a simple path for short inputs and nonstandard separators.
    def simple():
        return [v if v > 0 else OFFSET - v for v in map(int, raw.split())]

    if len(raw) < 2048 or raw[-1] != 10 or sys.byteorder != "little":
        return simple()

    table = bytearray(b"\xff" * 256)
    table[48:58] = range(10)
    table[45] = 16
    table[10] = table[32] = 32

    # Extend each block to a complete line (at most 12 bytes more).
    step = 24576
    whole = int.from_bytes
    ones = whole(b"\x01" * (step + 12), "little")
    digits = ones * 15
    low_bytes = whole(b"\xff\x00" * (step // 2 + 6), "little")
    untag = bytes(range(128)) * 2
    buf = bytearray()
    pos = 0
    while pos < len(raw):
        end = raw.find(b"\n", pos + step) + 1 or len(raw)
        block = raw[pos:end].translate(table)
        if b"\xff" in block or end - pos > step + 12:
            return simple()
        x = whole(block, "little")
        sep = (x >> 5) & ones
        minus = (x >> 4) & ones
        last = sep >> 8
        if sep & (last | 1):
            return simple()

        # Borrow from the next separator at every minus. The borrow runs
        # through all digits of that literal, including its last digit.
        negative = (sep - minus) & last
        # The byte at each digit now holds 10 * previous + current (<= 99).
        pairs = (x & digits) * 0x0A01
        # Mark separators two or three bytes after a separator, treating
        # the start of the block as a boundary too. These lack hundreds.
        short = sep * 0x01010000 | 0x010100
        hundreds = sep ^ (sep & short)
        # A fifth decimal digit is at most 1 (M <= 12000). Its low
        # bit also reads as zero for the minus in a token like -2000.
        fifth = (x << 40) & (hundreds ^ (hundreds & (short << 16)))

        # Put the low pair at the final digit and the high pair at the
        # separator. Tag both bytes so zeroes survive removal of the gaps.
        packed = (pairs & (last * 255)) ^ ((pairs << 24) & (hundreds * 255))
        if fifth:
            packed += fifth * 100
        packed ^= (last * 0x8080) ^ (negative << 13)
        compact = packed.to_bytes(end - pos, "little").translate(untag, b"\0")

        # Convert each pair of base-100 digits into one unsigned short.
        y = whole(compact, "little")
        values = (y & low_bytes) + 100 * ((y >> 8) & low_bytes)
        buf.extend(values.to_bytes(len(compact), "little"))
        pos = end
    return memoryview(buf).cast("H")


def _tarjan(adj, state, n, opp):
    # Only the residual graph matters. Committed literals have already
    # propagated, so an edge out of a true literal always ends at a true one.
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 5500))
    order = [0 if not s else -1 for s in state]
    stack = []
    clock = 1

    def visit(u):
        nonlocal clock
        clock += 1
        order[u] = low = start = clock
        stack.append(u)
        for v in adj[opp[u]]:
            d = order[v]
            if not d:
                d = visit(v)
                if not d:
                    return 0
            if 0 < d < low:
                low = d
        if low == start:
            # Negative discovery numbers identify finished components.
            while True:
                v = stack.pop()
                if order[opp[v]] == -start:
                    return 0
                order[v] = -start
                if v == u:
                    break
        return low

    for i in range(1, n + 1):
        for x in (i, opp[i]):
            if not order[x] and not visit(x):
                return False
    return True


def _sat(adj, n, m, literals, starts, opp):
    # Each (a OR b) adds -a -> b and -b -> a. Store edges from -a in adj[a].
    # For large, low-density graphs, seeding the queue with units can
    # resolve long chains. Elsewhere a doubled edge handles (a OR a).
    units = []
    it = iter(literals)
    if n >= 800 and n <= m <= 3 * n:
        for a, b in zip(it, it):
            if a == b:
                units.append(a)
            else:
                adj[a].append(b)
                adj[b].append(a)
    else:
        for a, b in zip(it, it):
            adj[a].append(b)
            adj[b].append(a)

    size = OFFSET + n + 1
    # 0 is unset, 1 true, 2 false. Sparse trials touch few entries.
    state = bytearray(size) if 4 * m < n else [0] * size
    for u in units:
        if state[u] == 2:
            return False
        if not state[u]:
            state[u] = 1
            state[opp[u]] = 2
            units.extend(adj[opp[u]])

    committed = bool(units)
    failures = rolled_back = 0
    for x in starts:
        # A variable appearing with just one sign can always take that sign.
        if state[x] or not adj[x] or not adj[opp[x]]:
            continue

        # A consistent implication closure can be kept permanently. Every
        # clause touching it is satisfied. A conflict forces the opposite.
        t = x
        while True:
            state[t] = 1
            state[opp[t]] = 2
            trail = [t]
            for u in trail:
                for v in adj[opp[u]]:
                    value = state[v]
                    if not value:
                        state[v] = 1
                        state[opp[v]] = 2
                        trail.append(v)
                    elif value == 2:
                        break
                else:
                    continue
                break
            else:
                committed = True
                break

            if t != x:
                return False
            # If the conflict came from u -> -u, the unit v = -u is
            # forced. Its reverse path forces -x as well, and can rule
            # out many other guesses that would hit the same conflict.
            t = v if v == opp[u] else opp[x]
            if committed:
                for v in trail:
                    state[v] = state[opp[v]] = 0
            else:
                state = bytearray(size) if 4 * m < n else [0] * size

            # Cap repeated scans of the same failed subgraph. Successful
            # trials visit disjoint vertices, so the total remains linear.
            failures += 1
            rolled_back += len(trail)
            if failures == 8 or rolled_back >= n:
                return _tarjan(adj, state, n, opp)
    return True


def _solve(tokens, dest=None):
    # One graph for the whole batch. Leave a gap between polarities to
    # keep the same numbering even when successive N values differ.
    cap = 0
    pos = 1
    for _ in range(tokens[0]):
        cap = max(cap, tokens[pos])
        pos += 2 + 2 * tokens[pos + 1]
    gap = OFFSET - cap - 1
    adj = [[] for _ in range(cap + 1)] + [None] * gap + [[] for _ in range(cap + 1)]
    opp = list(range(OFFSET, OFFSET + cap + 1)) + [0] * gap + list(range(cap + 1))

    out = []
    pos = 1
    for _ in range(tokens[0]):
        n, m = tokens[pos], tokens[pos + 1]
        pos += 2
        end = pos + 2 * m
        literals = tokens[pos:end]
        sparse = 4 * m < n
        if sparse:
            # Reuse these integers for building, searching and clearing.
            if isinstance(literals, memoryview):
                literals = literals.tolist()
            starts = literals
        else:
            starts = range(1, n + 1)
        ok = _sat(adj, n, m, literals, starts, opp)
        out.append(b"SAT\n" if ok else b"UNSAT\n")
        pos = end

        if end < len(tokens):
            if sparse:
                for v in starts:
                    adj[v].clear()
            else:
                for row in adj[1:n + 1]:
                    row.clear()
                for row in adj[OFFSET + 1:OFFSET + n + 1]:
                    row.clear()

    result = b"".join(out)
    if dest is None:
        return result
    with open(dest, "wb") as f:
        f.write(result)
    os._exit(0)


def solve_batch(raw):
    return _solve(_parse_ints(raw))


if __name__ == "__main__":
    gc.disable()
    root = os.getenv("MAKEFUN_INPUT_DIR", "/input")
    if os.path.isdir(root) and (names := os.listdir(root)):
        name, = names
        with open(root + "/" + name, "rb") as src:
            tokens = _parse_ints(src.read())
        output = os.getenv("MAKEFUN_OUTPUT_DIR", "/output")
        _solve(tokens, output + "/" + name[:-3] + ".out")
    raw = sys.stdin.buffer.read()
    if raw:
        sys.stdout.buffer.write(solve_batch(raw))
