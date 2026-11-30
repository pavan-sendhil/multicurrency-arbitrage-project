# Multicurrency Arbitrage Detection System

A high-performance, minimalist web application for detecting triangular and multi-currency foreign exchange arbitrage opportunities using algorithmic graph analysis. The system combines a pure Python DSA engine for core data structures and graph algorithms with a lightweight Flask web server and a single-page reactive dashboard.

---

## 1. Project Architecture (Strict 3-File Footprint)

The repository strictly contains 3 files with zero external compilation steps:

| File | Purpose |
| :--- | :--- |
| **`app.py`** | Unified Flask server and pure Python DSA core. Fetches live exchange rates via the free Frankfurter API (`urllib.request`), maintains an 11-currency Sample Market preset with guaranteed arbitrage loops, implements a custom Open Addressing Hash Table with linear probing, and executes all 3 graph engines (Edge List + Bellman-Ford, Adjacency Matrix + Floyd-Warshall, and Adjacency List + Brute-Force DFS) with microsecond telemetry. |
| **`templates/index.html`** | Minimalist single-page reactive UI styled with palette `#091413`, `#285A48`, `#408A71`, `#B0E4CC`. Built with vanilla HTML, CSS, and JavaScript (no React, Tailwind, or heavy external libraries). |
| **`README.md`** | Quickstart and technical documentation. |

---

## 2. Core Data Structures & Modes

Forex arbitrage exists when a sequence of currency exchanges yields a product of rates exceeding 1:
$$\prod_{i=1}^k \text{rate}(v_i, v_{i+1}) > 1.0 \iff \sum_{i=1}^k -\ln(\text{rate}(v_i, v_{i+1})) < 0$$

All exchange rates are transformed into directed edge weights $w(u, v) = -\ln(\text{rate}(u \to v))$, converting the multiplicative arbitrage problem into a negative-weight cycle and optimal path detection problem across 11 supported currencies (`USD`, `EUR`, `GBP`, `JPY`, `INR`, `AUD`, `CAD`, `CHF`, `SGD`, `CNY`, `NZD`).

### Symbol Resolution: Hash Table with Linear Probing
Currency symbols (`"USD"`, `"EUR"`, `"INR"`, etc.) are hashed into a prime-sized bucket array ($M = 37$) using custom open addressing with linear probing. The visualizer displays only the hash slots and probe sequences corresponding to currencies in the active path.

### Three Execution Modes

1. **Mode 1: Edge List + Bellman-Ford ($O(V \cdot E)$)**
   - **Data Structure**: Contiguous list of directed edge tuples/objects `(src, dst, rate, weight)`.
   - **Algorithm**: Initializes a virtual super-source (`dist[i] = 0.0` across all vertices) to catch global negative-weight cycles regardless of starting currency, and computes optimal multi-hop conversion routes for cross-currency pairs (`src != dst`).
   - **Path View**: Displays strictly the directed edges comprising the active arbitrage loop or optimal conversion route.

2. **Mode 2: Adjacency Matrix + Floyd-Warshall ($O(V^3)$)**
   - **Data Structure**: `dist[V][V]` and `next[V][V]` 2D matrices.
   - **Algorithm**: All-pairs shortest-path dynamic programming checking negative diagonal cycles (`dist[i][i] < 0`) and highest-yield synthetic cross-rates across all currency pairs simultaneously.
   - **Path View**: Displays matrix cell coordinates and a compact submatrix for currencies in the active path.

3. **Mode 3: Adjacency List + Brute-Force DFS ($O(V!)$)**
   - **Data Structure**: Dictionary/array of singly linked node chains (`Node(target, rate, weight, next)`).
   - **Algorithm**: Recursive backtracking DFS exploring all simple paths and cycles ($O(V!)$ worst-case factorial complexity). Finds the exact arbitrage cycle with complete linked-list node chains while demonstrating exponential operation growth compared to Mode 1.
   - **Path View**: Displays the linked-list node chains along the active path (`[USD] ●──▶ (EUR | 0.9300) ──▶ ∅`).

---

## 3. Quickstart & Running

### Prerequisites
- Python 3.8+
- Python package: `flask`

```bash
pip install flaskructure components only for the chosen path, eliminating clutter.
