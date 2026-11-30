import math
import time
import json
import urllib.request
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

CURRENCIES = ["USD", "EUR", "GBP", "JPY", "INR", "AUD", "CAD", "CHF", "SGD", "CNY", "NZD"]
INF = 1e12
EPS = 1e-9
M = 37  # Hash table size (open addressing, linear probing)


# ─────────────────────────────────────────────
#  Custom Hash Table (Open Addressing / Linear Probing)
# ─────────────────────────────────────────────

def ht_hash(key):
    h = 5381
    for c in key:
        h = ((h << 5) + h) + ord(c)
    return h % M

def ht_build(names):
    table = [{"key": "", "vertex_id": -1, "occupied": False, "probes": 0} for _ in range(M)]
    for vid, key in enumerate(names):
        slot = ht_hash(key)
        probes = 0
        while table[slot]["occupied"]:
            slot = (slot + 1) % M
            probes += 1
        table[slot] = {"key": key, "vertex_id": vid, "occupied": True, "probes": probes}
    return table

def ht_path_entries(table, path_ids, names):
    seen, result = set(), []
    for vid in path_ids:
        if not (0 <= vid < len(names)):
            continue
        key = names[vid]
        slot, probes = ht_hash(key), 0
        while table[slot]["occupied"] and probes < M:
            if table[slot]["key"] == key:
                if slot not in seen:
                    seen.add(slot)
                    result.append({"slot": slot, "occupied": True, "key": key,
                                   "vertex_id": vid, "probes": table[slot]["probes"]})
                break
            slot = (slot + 1) % M
            probes += 1
    return result


# ─────────────────────────────────────────────
#  Data Sources
# ─────────────────────────────────────────────

def get_preset_dataset():
    base = {
        "USD": 1.0,   "EUR": 0.92,  "GBP": 0.79, "JPY": 154.50,
        "INR": 84.40, "AUD": 1.54,  "CAD": 1.40, "CHF": 0.88,
        "SGD": 1.35,  "CNY": 7.25,  "NZD": 1.72,
    }
    # Near-fair base cross-rates (0.2% spread) → no accidental arbitrage loops
    pairs = {(a, b): (base[b] / base[a]) * 0.998
             for a in CURRENCIES for b in CURRENCIES if a != b}

    # ── Intentional 4-hop closed-loop: USD→EUR→GBP→CAD→USD (+~7.6%) ──
    pairs[("USD", "EUR")] = 0.930
    pairs[("EUR", "GBP")] = 0.865
    pairs[("GBP", "CAD")] = 1.820
    pairs[("CAD", "USD")] = 0.735

    # Dampen reverse/shortcut legs so only the 4-hop cycle is profitable
    pairs[("GBP", "USD")] = (base["USD"] / base["GBP"]) * 0.980
    pairs[("USD", "GBP")] = (base["GBP"] / base["USD"]) * 0.980
    pairs[("CAD", "EUR")] = (base["EUR"] / base["CAD"]) * 0.980
    pairs[("EUR", "CAD")] = (base["CAD"] / base["EUR"]) * 0.980
    pairs[("CAD", "GBP")] = (base["GBP"] / base["CAD"]) * 0.980
    pairs[("EUR", "USD")] = (base["USD"] / base["EUR"]) * 0.980
    pairs[("USD", "CAD")] = (base["CAD"] / base["USD"]) * 0.980

    return pairs, "Guaranteed 4-Hop Arbitrage Preset"


def fetch_live_rates():
    url = "https://api.frankfurter.app/latest?from=USD"
    with urllib.request.urlopen(url, timeout=4) as resp:
        data = json.loads(resp.read().decode())
    raw = data.get("rates", {})
    usd = {"USD": 1.0}
    for c in CURRENCIES:
        usd[c] = float(raw[c]) if c != "USD" and c in raw else 1.0
    pairs = {(a, b): (usd[b] / usd[a]) * 0.9995
             for a in CURRENCIES for b in CURRENCIES if a != b}
    return pairs, f"Live Frankfurter API ({data.get('date', 'Latest')})"


# ─────────────────────────────────────────────
#  Graph helpers
# ─────────────────────────────────────────────

def build_graph(pairs, names):
    n = len(names)
    idx = {c: i for i, c in enumerate(names)}
    rate_m = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    dist_m  = [[0.0 if i == j else INF for j in range(n)] for i in range(n)]
    next_m  = [[j   if i == j else -1  for j in range(n)] for i in range(n)]
    edges = []
    for (src, dst), rate in pairs.items():
        u, v = idx[src], idx[dst]
        w = -math.log(rate)
        edges.append({"u": u, "v": v, "src": src, "dst": dst, "rate": rate, "weight": w})
        rate_m[u][v] = rate
        dist_m[u][v] = w
        next_m[u][v] = v
    return edges, rate_m, dist_m, next_m


def _extract_cycle(parent, cycle_node, n, names):
    """Walk parent pointers to extract the actual negative cycle (as list of IDs)."""
    curr = cycle_node
    for _ in range(n):          # advance n hops to guarantee we're inside the cycle
        curr = parent[curr]
    start = curr

    visited, raw = {}, []
    while True:
        raw.append(curr)
        if curr in visited and curr == start:
            break
        if curr in visited:
            break
        visited[curr] = True
        curr = parent[curr]
        if len(raw) > n + 1:
            break

    forward = raw[::-1]
    if forward[0] != forward[-1]:
        forward.append(forward[0])
    return forward                # closed: forward[0] == forward[-1]


def _rotate_to(cycle, sid):
    """Rotate a closed cycle list so that sid is first (if present), else keep as-is."""
    inner = cycle[:-1]
    if sid in inner:
        i = inner.index(sid)
        return inner[i:] + inner[:i] + [sid]
    # sid not in cycle – start from the lexicographically smallest node for stability
    if inner:
        best_i = min(range(len(inner)), key=lambda x: inner[x])
        return inner[best_i:] + inner[:best_i] + [inner[best_i]]
    return cycle


def _rate_of_path(path_ids, edges, rate_m):
    """Multiply exchange rates along path_ids."""
    total = 1.0
    for i in range(len(path_ids) - 1):
        u, v = path_ids[i], path_ids[i + 1]
        # Try edge list first (exact), fall back to rate_m
        found = False
        for e in edges:
            if e["u"] == u and e["v"] == v:
                total *= e["rate"]
                found = True
                break
        if not found:
            total *= rate_m[u][v]
    return total


# ─────────────────────────────────────────────
#  Mode 1 – Edge List + Bellman-Ford
# ─────────────────────────────────────────────

def run_bellman_ford(edges, rate_m, names, sid, eid):
    n = len(names)
    t0 = time.perf_counter_ns()
    op_count = 0

    is_cycle_mode = (sid == eid)

    # ── Pass A: virtual super-source (dist=0 everywhere) for global cycle detection ──
    dist_g = [0.0] * n
    par_g  = [-1]  * n
    for _ in range(n - 1):
        for e in edges:
            op_count += 1
            u, v, w = e["u"], e["v"], e["weight"]
            if dist_g[u] + w < dist_g[v] - EPS:
                dist_g[v] = dist_g[u] + w
                par_g[v]  = u

    cycle_nodes = []
    for e in edges:
        op_count += 1
        u, v, w = e["u"], e["v"], e["weight"]
        if dist_g[u] + w < dist_g[v] - EPS:
            par_g[v] = u
            cycle_nodes.append(v)   # collect every relaxable node (may be in a cycle)

    # ── Helper: extract & score each detected cycle, pick most profitable ──
    def best_bf_cycle(prefer_start):
        best_r, best_p = 0.0, []
        seen_starts = set()
        for cn in cycle_nodes:
            # Walk n hops back to land inside cycle
            curr = cn
            for _ in range(n):
                curr = par_g[curr]
            if curr in seen_starts:
                continue
            seen_starts.add(curr)
            cp = _extract_cycle(par_g, cn, n, names)
            cr = _rate_of_path(cp, edges, rate_m)
            if cr > best_r:
                best_r, best_p = cr, cp
        return best_r, best_p

    # ── Pass B: standard single-source BF from sid (for src→dst routing) ──
    dist_s = [INF] * n
    par_s  = [-1]  * n
    dist_s[sid] = 0.0
    for _ in range(n - 1):
        for e in edges:
            op_count += 1
            u, v, w = e["u"], e["v"], e["weight"]
            if dist_s[u] < INF / 2 and dist_s[u] + w < dist_s[v] - EPS:
                dist_s[v] = dist_s[u] + w
                par_s[v]  = u

    # ── Build path ──
    path_ids  = []
    arbitrage = False
    total_rate = 1.0
    profit_pct = 0.0

    if is_cycle_mode:
        global_rate, global_path = best_bf_cycle(sid)
        if global_rate > 1.0 + EPS:
            path_ids   = _rotate_to(global_path, sid)
            total_rate = _rate_of_path(path_ids, edges, rate_m)
            profit_pct = (total_rate - 1.0) * 100.0
            arbitrage  = profit_pct > 0.0
    else:
        # Reconstruct shortest-weight path from BF Pass B
        if dist_s[eid] < INF / 2:
            curr, rev, seen = eid, [], set()
            while curr != -1 and len(rev) <= n:
                rev.append(curr)
                if curr == sid:
                    break
                if curr in seen:
                    break
                seen.add(curr)
                curr = par_s[curr]
            if rev and rev[-1] == sid:
                path_ids = rev[::-1]

        if not path_ids:
            path_ids = [sid, eid]       # fallback: direct hop

        total_rate = _rate_of_path(path_ids, edges, rate_m)
        direct     = rate_m[sid][eid]

        # Multi-hop beats direct?
        if direct > 0 and total_rate > direct * (1.0 + EPS):
            profit_pct = ((total_rate / direct) - 1.0) * 100.0
            arbitrage  = True
        # Global negative cycle in market? Surface the most profitable one
        elif cycle_nodes:
            global_rate, global_path = best_bf_cycle(sid)
            if global_rate > 1.0 + EPS:
                path_ids   = _rotate_to(global_path, sid)
                total_rate = _rate_of_path(path_ids, edges, rate_m)
                profit_pct = (total_rate - 1.0) * 100.0
                arbitrage  = True

    exec_us = (time.perf_counter_ns() - t0) / 1000.0

    path_edges = []
    for i in range(len(path_ids) - 1):
        u, v = path_ids[i], path_ids[i + 1]
        for e in edges:
            if e["u"] == u and e["v"] == v:
                path_edges.append({"src": e["src"], "dst": e["dst"],
                                   "rate": e["rate"], "weight": e["weight"]})
                break

    return {
        "mode": 1, "ds_name": "Edge List", "algorithm": "Bellman-Ford",
        "time_complexity": "O(V·E)", "space_complexity": "O(V+E)",
        "execution_time_us": round(exec_us, 2), "operation_count": op_count,
        "arbitrage_detected": arbitrage,
        "profit_percent": round(profit_pct, 4),
        "total_rate": round(total_rate, 6),
        "path": [names[i] for i in path_ids], "path_ids": path_ids,
        "data_structure_state": {"type": "edge_list", "edges": path_edges},
    }


# ─────────────────────────────────────────────
#  Mode 2 – Adjacency Matrix + Floyd-Warshall
# ─────────────────────────────────────────────

def run_floyd_warshall(edges, rate_m, dist_m, next_m, names, sid, eid):
    n = len(names)
    t0 = time.perf_counter_ns()

    d  = [row[:] for row in dist_m]
    r  = [row[:] for row in rate_m]
    nx = [row[:] for row in next_m]
    op_count = 0

    for k in range(n):
        for i in range(n):
            for j in range(n):
                op_count += 1
                if d[i][k] < INF / 2 and d[k][j] < INF / 2:
                    if d[i][k] + d[k][j] < d[i][j] - EPS:
                        d[i][j]  = d[i][k] + d[k][j]
                        nx[i][j] = nx[i][k]

    # ── Detect all negative-diagonal vertices → pick most profitable cycle ──
    neg_diag_nodes = [i for i in range(n) if d[i][i] < -EPS]

    def best_global_cycle(prefer_start):
        """Try all negative-diagonal starts; return (rate, path) for the most profitable."""
        best_r, best_p = 0.0, []
        candidates = ([prefer_start] if prefer_start in neg_diag_nodes else []) + \
                     [i for i in neg_diag_nodes if i != prefer_start]
        for start in candidates:
            cp = fw_cycle(start)
            cr = 1.0
            for i in range(len(cp) - 1):
                cr *= r[cp[i]][cp[i + 1]]
            if cr > best_r:
                best_r, best_p = cr, cp
        return best_r, best_p

    def fw_path_to(src, dst):
        """Reconstruct path src→…→dst using next matrix (guards against loops)."""
        path, seen, curr = [src], {src}, src
        for _ in range(n):
            nxt = nx[curr][dst]
            if nxt == -1:
                break
            path.append(nxt)
            if nxt == dst:
                break
            if nxt in seen:
                break
            seen.add(nxt)
            curr = nxt
        if path[-1] != dst:
            path.append(dst)
        return path

    def fw_cycle(start):
        """Reconstruct negative cycle starting at vertex `start`."""
        visited, raw, curr = {}, [], start
        for _ in range(2 * n):
            if curr in visited:
                loop_start = visited[curr]
                path_ids   = raw[loop_start:] + [curr]
                return path_ids
            visited[curr] = len(raw)
            raw.append(curr)
            nxt = nx[curr][start]
            if nxt == -1 or nxt == curr:
                break
            curr = nxt
        raw_path = raw[:]
        if raw_path and raw_path[0] != raw_path[-1]:
            raw_path.append(raw_path[0])
        return raw_path

    path_ids  = []
    arbitrage = False
    total_rate = 1.0
    profit_pct = 0.0
    is_cycle   = (sid == eid)

    if is_cycle:
        global_rate, global_path = best_global_cycle(sid)
        if global_rate > 1.0 + EPS:
            arbitrage  = True
            path_ids   = _rotate_to(global_path, sid)
            total_rate = _rate_of_path(path_ids, [
                {"u": u, "v": v, "rate": r[u][v], "weight": d[u][v]}
                for u in range(n) for v in range(n)], r)
            # Recompute directly from r matrix for accuracy
            total_rate = 1.0
            for i in range(len(path_ids) - 1):
                total_rate *= r[path_ids[i]][path_ids[i + 1]]
            profit_pct = (total_rate - 1.0) * 100.0
    else:
        # Best multi-hop path sid→eid via Floyd-Warshall shortest-weight result
        path_ids  = fw_path_to(sid, eid)
        for i in range(len(path_ids) - 1):
            total_rate *= r[path_ids[i]][path_ids[i + 1]]
        direct = r[sid][eid]

        if direct > 0 and total_rate > direct * (1.0 + EPS):
            profit_pct = ((total_rate / direct) - 1.0) * 100.0
            arbitrage  = True
        else:
            # Global arbitrage cycle exists – surface the most profitable one
            global_rate, global_path = best_global_cycle(sid)
            if global_rate > 1.0 + EPS:
                path_ids   = _rotate_to(global_path, sid)
                total_rate = 1.0
                for i in range(len(path_ids) - 1):
                    total_rate *= r[path_ids[i]][path_ids[i + 1]]
                profit_pct = (total_rate - 1.0) * 100.0
                arbitrage  = True

    exec_us = (time.perf_counter_ns() - t0) / 1000.0

    path_cells = [{"from": names[path_ids[i]], "to": names[path_ids[i + 1]],
                   "row": path_ids[i], "col": path_ids[i + 1],
                   "rate": r[path_ids[i]][path_ids[i + 1]],
                   "weight": d[path_ids[i]][path_ids[i + 1]]}
                  for i in range(len(path_ids) - 1)]

    return {
        "mode": 2, "ds_name": "Adjacency Matrix", "algorithm": "Floyd-Warshall",
        "time_complexity": "O(V³)", "space_complexity": "O(V²)",
        "execution_time_us": round(exec_us, 2), "operation_count": op_count,
        "arbitrage_detected": arbitrage,
        "profit_percent": round(profit_pct, 4),
        "total_rate": round(total_rate, 6),
        "path": [names[i] for i in path_ids], "path_ids": path_ids,
        "data_structure_state": {"type": "adjacency_matrix", "path_cells": path_cells},
    }


# ─────────────────────────────────────────────
#  Mode 3 – Adjacency List + Brute-Force DFS
# ─────────────────────────────────────────────

def run_dfs(edges, rate_m, names, sid, eid):
    n = len(names)
    t0 = time.perf_counter_ns()

    adj = {i: [] for i in range(n)}
    for e in edges:
        adj[e["u"]].append((e["v"], e["rate"]))

    op_count = 0
    best = {"rate": 0.0, "path": []}
    is_cycle = (sid == eid)

    def dfs_cycle(u, start, depth, cur_rate, path_set, path_list):
        nonlocal op_count
        if depth > n:
            return
        for v, rate in adj[u]:
            op_count += 1
            nr = cur_rate * rate
            if v == start and depth >= 2:
                if nr > best["rate"]:
                    best["rate"] = nr
                    best["path"] = path_list + [start]
            elif v not in path_set and depth < n:
                dfs_cycle(v, start, depth + 1, nr, path_set | {v}, path_list + [v])

    def dfs_path(u, target, depth, cur_rate, path_set, path_list):
        nonlocal op_count
        if depth > n:
            return
        for v, rate in adj[u]:
            op_count += 1
            nr = cur_rate * rate
            if v == target:
                if nr > best["rate"]:
                    best["rate"] = nr
                    best["path"] = path_list + [target]
            elif v not in path_set and v != target and depth < n:
                dfs_path(v, target, depth + 1, nr, path_set | {v}, path_list + [v])

    if is_cycle:
        # Try requested start first; fall back to global search
        dfs_cycle(sid, sid, 1, 1.0, {sid}, [sid])
        if best["rate"] <= 1.0 + EPS:
            for s in range(n):
                if s != sid:
                    dfs_cycle(s, s, 1, 1.0, {s}, [s])
        arbitrage  = best["rate"] > 1.0 + EPS and len(best["path"]) >= 3
        profit_pct = (best["rate"] - 1.0) * 100.0 if arbitrage else 0.0

    else:
        # Find the highest-rate path from sid→eid (all simple paths)
        dfs_path(sid, eid, 1, 1.0, {sid}, [sid])
        direct = rate_m[sid][eid]

        if direct > 0 and best["rate"] > direct * (1.0 + EPS):
            profit_pct = ((best["rate"] / direct) - 1.0) * 100.0
            arbitrage  = True
        else:
            # Also check for a global arbitrage cycle anywhere in the graph
            cycle_best = {"rate": 0.0, "path": []}
            orig_best  = best
            best       = cycle_best
            for s in range(n):
                dfs_cycle(s, s, 1, 1.0, {s}, [s])
            cycle_best = best
            best       = orig_best  # restore path best

            if cycle_best["rate"] > 1.0 + EPS and len(cycle_best["path"]) >= 3:
                # Surface global cycle, rotating to sid if present
                cp = cycle_best["path"]
                if sid in cp:
                    i  = cp.index(sid)
                    inner = cp[:-1]
                    cp = inner[i:] + inner[:i] + [sid]
                best["rate"] = cycle_best["rate"]
                best["path"] = cp
                profit_pct   = (cycle_best["rate"] - 1.0) * 100.0
                arbitrage    = True
            else:
                profit_pct = ((best["rate"] / direct) - 1.0) * 100.0 if direct > 0 else 0.0
                arbitrage  = False

    exec_us   = (time.perf_counter_ns() - t0) / 1000.0
    path_ids  = best["path"]
    path_names = [names[i] for i in path_ids]

    nodes = [{"from": names[path_ids[i]], "to": names[path_ids[i + 1]],
              "rate": rate_m[path_ids[i]][path_ids[i + 1]]}
             for i in range(len(path_ids) - 1)]

    return {
        "mode": 3, "ds_name": "Adjacency List (Brute-Force DFS)", "algorithm": "Brute-Force DFS",
        "time_complexity": "O(V!)", "space_complexity": "O(V)",
        "execution_time_us": round(exec_us, 2), "operation_count": op_count,
        "arbitrage_detected": arbitrage,
        "profit_percent": round(profit_pct, 4),
        "total_rate": round(best["rate"], 6),
        "path": path_names, "path_ids": path_ids,
        "data_structure_state": {"type": "adjacency_list", "nodes": nodes},
    }


# ─────────────────────────────────────────────
#  Flask Routes
# ─────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/run")
def run_arbitrage():
    mode       = request.args.get("mode", "1")
    source     = request.args.get("source", "preset")
    start_curr = request.args.get("start", "USD").upper()
    end_curr   = request.args.get("end",   start_curr).upper()

    is_fallback = False
    if source == "live":
        try:
            pairs, data_source = fetch_live_rates()
        except Exception as exc:
            pairs, _ = get_preset_dataset()
            data_source = f"Preset Fallback (Live API Error: {str(exc)[:40]}...)"
            is_fallback = True
    else:
        pairs, data_source = get_preset_dataset()

    edges, rate_m, dist_m, next_m = build_graph(pairs, CURRENCIES)
    ht  = ht_build(CURRENCIES)
    sid = CURRENCIES.index(start_curr) if start_curr in CURRENCIES else 0
    eid = CURRENCIES.index(end_curr)   if end_curr   in CURRENCIES else sid

    if mode == "1":
        result = run_bellman_ford(edges, rate_m, CURRENCIES, sid, eid)
    elif mode == "2":
        result = run_floyd_warshall(edges, rate_m, dist_m, next_m, CURRENCIES, sid, eid)
    else:
        result = run_dfs(edges, rate_m, CURRENCIES, sid, eid)

    result["hash_table"]  = ht_path_entries(ht, result.pop("path_ids", []), CURRENCIES)
    result["data_source"] = data_source
    result["is_fallback"] = is_fallback
    result["currencies"]  = CURRENCIES
    result["edge_count"]  = len(pairs)
    return jsonify(result)


if __name__ == "__main__":
    print("Multicurrency Arbitrage Detection System running on http://127.0.0.1:5001")
    app.run(host="127.0.0.1", port=5001, debug=True)
