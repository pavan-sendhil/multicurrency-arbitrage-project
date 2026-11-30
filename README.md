# Multicurrency Arbitrage Detection System

A high-performance, minimalist web application for detecting triangular and multi-currency foreign exchange arbitrage opportunities using algorithmic graph analysis. The system combines a pure C engine for low-level data structures and algorithms with a lightweight Python Flask web wrapper and a single-page reactive dashboard.

---

## 1. Project Architecture (Strict 4-File Footprint)

The repository strictly contains 4 files:

| File | Purpose |
| :--- | :--- |
| **`arbitrage.c`** | Pure C DSA core. Implements an Open Addressing Hash Table with linear probing, exchange rate logarithmic transformation, and 3 graph data structures (Edge List, Adjacency Matrix, Adjacency List). Emits performance telemetry and data structure state strictly for the chosen path via JSON to `stdout`. |
| **`app.py`** | Minimal Flask server. Fetches live rates from the free Frankfurter API, calculates full cross-rate matrices, provides a guaranteed 4-hop arbitrage preset dataset, and pipes graph data to `./arbitrage`. |
| **`templates/index.html`** | Minimalist single-page UI styled with palette `#091413`, `#285A48`, `#408A71`, `#B0E4CC`. No React, Tailwind, or heavy external libraries. |
| **`README.md`** | Quickstart and technical documentation. |

---

## 2. Core Data Structures & Modes

Forex arbitrage exists when a sequence of currency exchanges yields a product of rates exceeding 1:
$$\prod_{i=1}^k \text{rate}(v_i, v_{i+1}) > 1.0 \iff \sum_{i=1}^k -\ln(\text{rate}(v_i, v_{i+1})) < 0$$

All rates are transformed into directed edge weights $w(u, v) = -\ln(\text{rate}(u \to v))$, turning the multiplicative arbitrage problem into a negative-weight cycle detection problem.

### Symbol Resolution: Hash Table with Linear Probing
Currency symbols (`"USD"`, `"EUR"`, etc.) are hashed into a prime-sized bucket array ($M = 37$) using open addressing with linear probing. The visualizer displays only the hash slots corresponding to currencies in the active path.

### Three Execution Modes
1. **Mode 1: Edge List**
   - **Data Structure**: `struct Edge edges[E]` array storing directed edges.
   - **Path View**: Displays strictly the directed edges comprising the chosen path.

2. **Mode 2: Adjacency Matrix**
   - **Data Structure**: `dist[V][V]` and `next[V][V]` 2D matrices.
   - **Path View**: Displays matrix cell coordinates and a compact submatrix for currencies in the active path.

3. **Mode 3: Adjacency List + Brute-Force DFS**
   - **Data Structure**: Array of singly linked list heads (`struct Node* adj[V]`).
   - **Algorithm**: Recursive backtracking DFS exploring all simple paths/cycles ($O(V!)$ worst-case factorial complexity). Finds the exact 4-hop arbitrage cycle with complete linked-list node chains while demonstrating exponential operation growth.
   - **Path View**: Displays the linked-list node chains along the active path (`[USD] ●──▶ (EUR | 0.9300) ──▶ ∅`).

---

## 3. Quickstart & Running

### Prerequisites
- GCC / Clang
- Python 3.8+
- Python packages: `flask`, `requests`

```bash
pip install flask requests
```

### Build & Run
1. **Compile the C Core (Optional - `app.py` compiles automatically if binary is absent):**
   ```bash
   gcc -O2 -Wall -Wextra arbitrage.c -o arbitrage -lm
   ```

2. **Start the Flask Web Server:**
   ```bash
   python3 app.py
   ```

3. **Open the Dashboard in your Browser:**
   ```
   http://127.0.0.1:5001
   ```

---

## 4. UI Capabilities

- **From / To Currency Dropdowns**: Choose any starting currency and target currency (e.g. `USD -> USD` for circular arbitrage loops, or `USD -> JPY` for multi-hop optimal conversion routing).
- **Custom Theme**: Minimalist aesthetic with palette `#091413`, `#285A48`, `#408A71`, and `#B0E4CC`.
- **Live vs. Preset Dataset**: Switch between the Live Frankfurter API and the guaranteed 4-hop preset.
- **Path-Filtered Data Structure Visualizer**: Shows data structure components only for the chosen path, eliminating clutter.
