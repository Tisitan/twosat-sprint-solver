import gc
import os
import sys


def _parse_ints(raw):
    """Parse whitespace-separated decimal integers using CPython's C _json scanner."""
    if len(raw) >= 4096:
        try:
            import _json

            def ctx():
                pass

            ctx.__dict__.update(
                strict=True,
                object_hook=None,
                object_pairs_hook=None,
                array_hook=None,
                parse_float=float,
                parse_int=int,
                parse_constant=None,
                parse_object=None,
                parse_array=None,
                parse_string=None,
                memo={},
            )
            trans = bytes.maketrans(b" \n", b",,")
            body = raw[:-1] if raw[-1] == 10 else raw.rstrip()
            text = "[" + body.translate(trans).decode("ascii") + "]"
            tokens, end = _json.make_scanner(ctx)(text, 0)
            if end == len(text):
                return tokens
        except Exception:
            pass
    return list(map(int, raw.split()))


def solve_batch(raw):
    """Solve a batch of 2-SAT formulas and return newline-terminated SAT/UNSAT bytes."""
    tokens = _parse_ints(raw)
    t = tokens[0]
    pos = 1

    s_stack = []
    p_stack = []
    dfs_stack = []
    units = []
    queue = []
    s_push = s_stack.append
    s_pop = s_stack.pop
    p_push = p_stack.append
    p_pop = p_stack.pop
    d_push = dfs_stack.append
    d_pop = dfs_stack.pop
    u_push = units.append
    q_push = queue.append
    q_pop = queue.pop
    out = []
    out_append = out.append

    # Reusable sparse buffers indexed directly by signed literals (-cap..-1, 1..cap)
    cap = 0
    sp_adj = []
    sp_disc = []

    for inst in range(t):
        n = tokens[pos]
        m = tokens[pos + 1]
        cpos = pos + 2
        end = cpos + (m << 1)
        sparse = (m << 2) < n * 3

        if sparse:
            if n > cap:
                cap = n
                size = (cap << 1) + 1
                sp_adj = [[] for _ in range(size)]
                sp_disc = [0] * size
            adj = sp_adj
            disc = sp_disc
            starts = set(tokens[cpos:end])
        else:
            size = (n << 1) + 1
            adj = [[] for _ in range(size)]
            disc = [0] * size
            starts = range(1, n + 1)

        # Store (~a -> b) in adj[a] and (~b -> a) in adj[b] to skip negations while building
        for a, b in zip(tokens[cpos:end:2], tokens[cpos + 1 : end : 2]):
            if a != b:
                adj[a].append(b)
                adj[b].append(a)
            else:
                u_push(a)
        pos = end

        done = (n << 1) + 1
        done_false = done + 1
        cid = done_false
        sat = True

        # Phase 1: Unit propagation resolves forced literals and chains in one linear pass
        if units:
            for u in units:
                du = disc[u]
                if du == done_false:
                    sat = False
                    break
                if not du:
                    disc[u] = done
                    disc[-u] = done_false
                    q_push(u)
            units.clear()

            while sat and queue:
                u = q_pop()
                for v in adj[-u]:
                    dv = disc[v]
                    if not dv:
                        disc[v] = done
                        disc[-v] = done_false
                        q_push(v)
                    elif dv == done_false:
                        sat = False
                        break
            queue.clear()

        # Phase 2: Iterative Gabow SCC with pure-literal, complementary-SCC, and early-UNSAT pruning
        if sat:
            timer = 0
            for x in starts:
                if disc[x]:
                    continue
                nx = -x
                if not adj[x] or not adj[nx]:
                    disc[x] = done
                    disc[nx] = done
                    continue

                timer += 1
                disc[x] = timer
                s_push(x)
                p_push(timer)
                d_push(x)

                while dfs_stack:
                    u = dfs_stack[-1]
                    nbrs = adj[-u]
                    while nbrs:
                        v = nbrs.pop()
                        dv = disc[v]
                        if not dv:
                            nv = -v
                            vnbrs = adj[nv]
                            if not vnbrs:
                                disc[v] = done
                                if not disc[nv]:
                                    disc[nv] = done
                                continue
                            timer += 1
                            disc[v] = timer
                            s_push(v)
                            p_push(timer)
                            d_push(v)
                            u = v
                            nbrs = vnbrs
                        elif dv < done and p_stack[-1] > dv:
                            while p_stack[-1] > dv:
                                p_pop()
                            top = p_stack[-1]
                            if top <= disc[-u] < done or top <= disc[-v] < done:
                                sat = False
                                break
                    else:
                        d_pop()
                        if p_stack[-1] == disc[u]:
                            p_pop()
                            if s_stack[-1] == u:
                                s_pop()
                                disc[u] = done
                                nu = -u
                                if not disc[nu]:
                                    disc[nu] = done
                            else:
                                cid += 1
                                while True:
                                    w = s_pop()
                                    nw = -w
                                    if disc[nw] == cid:
                                        sat = False
                                        break
                                    disc[w] = cid
                                    if not disc[nw]:
                                        disc[nw] = done
                                    if w == u:
                                        break
                                if not sat:
                                    break
                        continue
                    break
                if not sat:
                    break

            s_stack.clear()
            p_stack.clear()
            dfs_stack.clear()

        out_append(b"SAT\n" if sat else b"UNSAT\n")
        if sparse and inst + 1 < t:
            for x in starts:
                if adj[x]:
                    adj[x].clear()
                disc[x] = 0
                disc[-x] = 0

    return b"".join(out)


def main():
    gc.disable()
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")

    in_file = None
    try:
        for name in os.listdir(in_dir):
            if name.endswith(".in"):
                in_file = name
                break
    except OSError:
        pass

    if in_file is not None:
        in_fd = os.open(f"{in_dir}/{in_file}", os.O_RDONLY)
        size = os.fstat(in_fd).st_size
        raw = os.read(in_fd, size) if size > 0 else b""
        while len(raw) < size:
            chunk = os.read(in_fd, size - len(raw))
            if not chunk:
                break
            raw += chunk
        os.close(in_fd)

        ans = solve_batch(raw)

        out_fd = os.open(
            f"{out_dir}/{in_file[:-3]}.out",
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            0o644,
        )
        view = memoryview(ans)
        while view:
            view = view[os.write(out_fd, view) :]
        os.close(out_fd)
        os._exit(0)
    else:
        raw = sys.stdin.buffer.read()
        if raw:
            sys.stdout.buffer.write(solve_batch(raw))


if __name__ == "__main__":
    main()
