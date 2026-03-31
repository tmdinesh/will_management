# Digital Will & Asset Inheritance Blockchain

A production-style blockchain for managing digital wills, built with **Python 3**, **Flask**, **SHA-256 Proof-of-Work**, real HTTP multi-node networking, and a full browser dashboard. Fully Dockerized for one-command deployment.

---

## Architecture

```
┌──────────────────┐   HTTP gossip    ┌──────────────────┐
│  Lawyer :5000    │ ───────────────→ │  Bank    :5001   │
│  LAWYER_NODE     │ ←─────────────── │  BANK_NODE       │
└──────────┬───────┘                  └──────────┬───────┘
           │                                     │
           └──────────┬──────────────────────────┘
                      ↓
               ┌──────────────┐
               │  Court :5002 │
               │  COURT_NODE  │
               └──────────────┘

frontend/index.html   ←───  opens in browser, talks to any node
```

---

## File Layout

| File | Purpose |
|---|---|
| `will_transaction.py` | `WillTransaction` dataclass — domain fields, `validate()`, serialisation |
| `blockchain.py` | `Block` + `Blockchain` — PoW mining, genesis block, JSON persistence, conflict resolution |
| `node.py` | Flask HTTP node — 10 REST endpoints, `--port/--node-id/--peers` CLI, CORS, gossip broadcast |
| `frontend/index.html` | Single-page browser dashboard (no build step required) |
| `Dockerfile` | Python 3.11-slim image, non-root user, health check |
| `docker-compose.yml` | 3-node cluster with auto-peer wiring and named volumes |
| `.dockerignore` | Minimal build context |
| `requirements.txt` | `flask`, `requests`, `flask-cors` |

---

## Option A — Docker (Recommended)

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running

### Start the 3-node cluster

```bash
docker compose up --build
```

That's it. Docker will:
1. Build a single image for all three nodes
2. Start `lawyer` (5000), `bank` (5001), `court` (5002) in order
3. Auto-register each node's peers via the `PEERS` env var
4. Persist chain data in named volumes (`lawyer-data`, `bank-data`, `court-data`)

### Open the dashboard
Just open `frontend/index.html` in your browser — no web server needed.

### Useful commands

```bash
docker compose up --build -d      # detached (background)
docker compose logs -f            # follow all node logs
docker compose logs -f lawyer     # follow one node
docker compose down               # stop (keeps volume data)
docker compose down -v            # stop + wipe all chain data
docker compose restart court      # restart single node
```

---

## Option B — Local (No Docker)

### Setup

```bash
pip install -r requirements.txt
```

### Start 3 nodes (3 terminals)

```bash
# Terminal 1
python node.py --port 5000 --node-id LAWYER_NODE --peers http://127.0.0.1:5001 http://127.0.0.1:5002

# Terminal 2
python node.py --port 5001 --node-id BANK_NODE --peers http://127.0.0.1:5000 http://127.0.0.1:5002

# Terminal 3
python node.py --port 5002 --node-id COURT_NODE --peers http://127.0.0.1:5000 http://127.0.0.1:5001
```

> The `--peers` flag auto-registers sibling nodes in the background — no manual curl registration needed.

### Open the dashboard
Double-click `frontend/index.html`.

---

## REST API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET`  | `/health`                | Node status, block count, peer count, chain validity |
| `POST` | `/transactions/new`      | Validate and queue a `WillTransaction` |
| `GET`  | `/transactions/pending`  | View unmined transaction pool |
| `GET`  | `/mine`                  | Run PoW, create block, broadcast to peers |
| `GET`  | `/chain`                 | Full local blockchain |
| `POST` | `/nodes/register`        | Register peer node URLs |
| `GET`  | `/nodes/peers`           | List registered peers |
| `GET`  | `/nodes/resolve`         | Replace chain with longest valid peer chain |
| `POST` | `/blocks/receive`        | Accept gossip-broadcast block from peer |
| `GET`  | `/will/status/<id>`      | All chain transactions for a testator ID |

---

## Proof-of-Work Mining

```
nonce = 0
loop:
    data = JSON({index, previous_hash, timestamp, transactions, nonce})
    hash = SHA-256(data)
    if hash.startswith("0000"):
        break       ← valid block
    nonce += 1
```

Difficulty controlled by `DIFFICULTY_PREFIX = "0000"` in `blockchain.py`.

---

## Full Demo Scenario (curl)

```bash
# ── Step 1: Node A — WILL_CREATION ──────────────────────────────────────────
curl -s -X POST http://127.0.0.1:5000/transactions/new \
  -H "Content-Type: application/json" \
  -d '{"transaction_type":"WILL_CREATION","testator_id":"JOHN_DOE_2024","executor_id":"ADV_SHARMA","beneficiary_id":"ALICE_DOE","asset_type":"real_estate","asset_id":"PROP_DELHI_001","asset_value":"5000000","conditions":"age>=21","digital_signature":"SIG_ADV_SHARMA_001"}'

# ── Step 2: Node A — Mine ───────────────────────────────────────────────────
curl -s http://127.0.0.1:5000/mine

# ── Step 3: Node B — ASSET_TRANSFER ─────────────────────────────────────────
curl -s -X POST http://127.0.0.1:5001/transactions/new \
  -H "Content-Type: application/json" \
  -d '{"transaction_type":"ASSET_TRANSFER","testator_id":"JOHN_DOE_2024","executor_id":"ADV_SHARMA","beneficiary_id":"ALICE_DOE","asset_type":"bank_account","asset_id":"SBI_ACC_9876","asset_value":"1200000","conditions":"","digital_signature":"SIG_BANK_NODE_001"}'

# ── Step 4: Node B — Mine ───────────────────────────────────────────────────
curl -s http://127.0.0.1:5001/mine

# ── Step 5: Node C — EXECUTOR_APPROVAL ──────────────────────────────────────
curl -s -X POST http://127.0.0.1:5002/transactions/new \
  -H "Content-Type: application/json" \
  -d '{"transaction_type":"EXECUTOR_APPROVAL","testator_id":"JOHN_DOE_2024","executor_id":"ADV_SHARMA","asset_id":"SBI_ACC_9876","digital_signature":"SIG_COURT_SEAL_001"}'

# ── Step 6: Node C — Mine ───────────────────────────────────────────────────
curl -s http://127.0.0.1:5002/mine

# ── Step 7: Verify all 3 chains are identical ────────────────────────────────
curl -s http://127.0.0.1:5000/chain | python -m json.tool
curl -s http://127.0.0.1:5001/chain | python -m json.tool
curl -s http://127.0.0.1:5002/chain | python -m json.tool

# ── Step 8: Query will status ───────────────────────────────────────────────
curl -s http://127.0.0.1:5000/will/status/JOHN_DOE_2024 | python -m json.tool
```

---

## WillTransaction Fields

| Field | Values |
|---|---|
| `transaction_type` | `WILL_CREATION` · `ASSET_TRANSFER` · `BENEFICIARY_CLAIM` · `EXECUTOR_APPROVAL` |
| `testator_id` | Deceased person's ID |
| `executor_id` | Lawyer / court-appointed executor ID |
| `beneficiary_id` | Beneficiary's ID |
| `asset_type` | `real_estate` · `bank_account` · `crypto_wallet` · `stocks` |
| `asset_id` | Unique asset identifier |
| `asset_value` | Monetary or descriptive value |
| `conditions` | e.g. `"age>=21"`, `"marriage"` |
| `digital_signature` | Cryptographic signature of the issuing party |
