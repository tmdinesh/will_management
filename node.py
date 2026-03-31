"""
node.py
-------
Flask HTTP node for the Digital Will & Asset Inheritance Blockchain.

Usage
-----
    python node.py --port 5000 --node-id LAWYER_NODE [--peers http://host:5001 http://host:5002]

Endpoints
---------
    GET  /health                Return node health & stats
    POST /transactions/new      Add a pending WillTransaction
    GET  /transactions/pending  View all pending (unmined) transactions
    GET  /mine                  Mine pending tx into a block, broadcast to peers
    GET  /chain                 Return the full local chain as JSON
    POST /nodes/register        Register peer node URLs
    GET  /nodes/peers           Return current peer list
    GET  /nodes/resolve         Trigger Nakamoto longest-chain consensus
    POST /blocks/receive        Accept a broadcast block from a peer
    GET  /will/status/<id>      Query all transactions for a testator ID
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time

import requests
from flask import Flask, jsonify, request
from flask_cors import CORS

from blockchain import Blockchain, DIFFICULTY_PREFIX
from will_transaction import WillTransaction

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
    level=logging.INFO,
)
log = logging.getLogger("willchain")

# ---------------------------------------------------------------------------
# App + global state
# ---------------------------------------------------------------------------

app = Flask(__name__)
CORS(app)

# Filled in by CLI args at startup
PORT: int = 5000
NODE_ID: str = "DEFAULT_NODE"
blockchain: Blockchain = None        # type: ignore[assignment]
peers: set[str] = set()

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _broadcast_block(block_dict: dict) -> None:
    """POST the newly mined block to all registered peers (non-blocking)."""
    for peer_url in list(peers):
        try:
            url = f"{peer_url.rstrip('/')}/blocks/receive"
            r = requests.post(url, json=block_dict, timeout=5)
            log.info("Broadcast block to %s → %s", peer_url, r.status_code)
        except requests.RequestException as exc:
            log.warning("Broadcast to %s failed: %s", peer_url, exc)


def _auto_register_peers(peer_urls: list[str], retry_secs: int = 3, attempts: int = 10) -> None:
    """
    Background thread: wait for sibling nodes to be ready, then POST
    /nodes/register on each of them so they know about us, and register
    them in our own peer set.
    """
    our_address = f"http://127.0.0.1:{PORT}"
    time.sleep(retry_secs)          # give Flask time to start

    for attempt in range(attempts):
        all_up = True
        for peer_url in peer_urls:
            try:
                requests.get(f"{peer_url.rstrip('/')}/health", timeout=3)
                peers.add(peer_url.rstrip("/"))

                # Tell the peer about us
                requests.post(
                    f"{peer_url.rstrip('/')}/nodes/register",
                    json={"nodes": [our_address]},
                    timeout=3,
                )
                log.info("Auto-registered with peer %s", peer_url)
            except requests.RequestException:
                all_up = False
                log.warning("Peer %s not ready yet (attempt %d/%d)", peer_url, attempt + 1, attempts)

        if all_up:
            break
        time.sleep(retry_secs)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.route("/health", methods=["GET"])
def health():
    """GET /health — node status and chain summary."""
    last = blockchain.last_block
    return jsonify({
        "status":        "ok",
        "node_id":       NODE_ID,
        "port":          PORT,
        "blocks":        len(blockchain.chain),
        "pending_tx":    len(blockchain.pending_transactions),
        "peers":         sorted(peers),
        "peer_count":    len(peers),
        "last_hash":     last.hash,
        "last_index":    last.index,
        "difficulty":    DIFFICULTY_PREFIX,
        "chain_valid":   blockchain.is_chain_valid(),
    }), 200


@app.route("/transactions/new", methods=["POST"])
def new_transaction():
    """
    POST /transactions/new

    Body (JSON)
    -----------
    {
        "transaction_type": "WILL_CREATION",
        "testator_id":      "JOHN_DOE_2024",
        "executor_id":      "ADV_SHARMA",
        "beneficiary_id":   "ALICE_DOE",
        "asset_type":       "real_estate",
        "asset_id":         "PROP_DELHI_001",
        "asset_value":      "5000000",
        "conditions":       "age>=21",
        "digital_signature":"SIG_SHARMA_001"
    }
    """
    data = request.get_json(force=True)
    if not data:
        return jsonify({"error": "JSON body required"}), 400

    try:
        tx = WillTransaction(
            transaction_type=data.get("transaction_type", ""),
            testator_id=data.get("testator_id", ""),
            executor_id=data.get("executor_id", ""),
            beneficiary_id=data.get("beneficiary_id", ""),
            asset_type=data.get("asset_type", "N/A"),
            asset_id=data.get("asset_id", ""),
            asset_value=data.get("asset_value", ""),
            conditions=data.get("conditions", ""),
            digital_signature=data.get("digital_signature", ""),
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    ok, reason = tx.validate()
    if not ok:
        return jsonify({"error": reason}), 422

    block_index = blockchain.add_transaction(tx)
    log.info("Transaction queued → block #%d  [%s]", block_index, tx.transaction_type)
    return jsonify({
        "message":     f"Transaction will be included in block #{block_index}.",
        "transaction": tx.to_dict(),
        "pending_now": len(blockchain.pending_transactions),
    }), 201


@app.route("/transactions/pending", methods=["GET"])
def pending_transactions():
    """GET /transactions/pending — return the current unmined transaction pool."""
    return jsonify({
        "node_id": NODE_ID,
        "count":   len(blockchain.pending_transactions),
        "pending": blockchain.pending_transactions,
    }), 200


@app.route("/mine", methods=["GET"])
def mine():
    """
    GET /mine — run PoW, create block, broadcast to all peers.
    """
    if not blockchain.pending_transactions:
        return jsonify({"message": "No pending transactions to mine."}), 400

    new_block = blockchain.mine_block(miner_id=NODE_ID)
    block_dict = new_block.to_dict()

    log.info("Mined block #%d  nonce=%d  hash=%s…", new_block.index, new_block.nonce, new_block.hash[:16])

    # Gossip broadcast in a background thread so we return immediately
    threading.Thread(target=_broadcast_block, args=(block_dict,), daemon=True).start()

    return jsonify({
        "message": f"Block #{new_block.index} mined and broadcast.",
        "block":   block_dict,
    }), 200


@app.route("/chain", methods=["GET"])
def get_chain():
    """GET /chain — full local blockchain."""
    return jsonify({
        "node_id": NODE_ID,
        "chain":   [b.to_dict() for b in blockchain.chain],
        "length":  len(blockchain.chain),
        "valid":   blockchain.is_chain_valid(),
    }), 200


@app.route("/nodes/register", methods=["POST"])
def register_nodes():
    """
    POST /nodes/register

    Body: { "nodes": ["http://127.0.0.1:5001", ...] }
    """
    data = request.get_json(force=True)
    nodes_list = data.get("nodes", [])
    if not nodes_list:
        return jsonify({"error": "Supply a list of node URLs in 'nodes'."}), 400

    our = f"http://127.0.0.1:{PORT}"
    for node_url in nodes_list:
        clean = node_url.rstrip("/")
        if clean != our:
            peers.add(clean)
            log.info("Registered peer: %s", clean)

    return jsonify({
        "message":     "Peers registered.",
        "total_peers": sorted(peers),
    }), 201


@app.route("/nodes/peers", methods=["GET"])
def get_peers():
    """GET /nodes/peers — list all registered peers."""
    return jsonify({
        "node_id":  NODE_ID,
        "peers":    sorted(peers),
        "count":    len(peers),
    }), 200


@app.route("/nodes/resolve", methods=["GET"])
def resolve_conflicts():
    """GET /nodes/resolve — Nakamoto longest-chain consensus."""
    peer_chains: list[list[dict]] = []
    for peer_url in list(peers):
        try:
            resp = requests.get(f"{peer_url.rstrip('/')}/chain", timeout=5)
            if resp.status_code == 200:
                peer_chains.append(resp.json()["chain"])
        except requests.RequestException as exc:
            log.warning("Resolve: could not reach %s: %s", peer_url, exc)

    replaced = blockchain.resolve_conflicts(peer_chains)
    if replaced:
        log.info("Chain replaced — now %d blocks.", len(blockchain.chain))
        return jsonify({
            "message": "Chain replaced with a longer valid peer chain.",
            "chain":   [b.to_dict() for b in blockchain.chain],
        }), 200
    return jsonify({
        "message": "Local chain is authoritative.",
        "chain":   [b.to_dict() for b in blockchain.chain],
    }), 200


@app.route("/blocks/receive", methods=["POST"])
def receive_block():
    """
    POST /blocks/receive — accept a gossiped block from a peer.
    Verifies hash integrity, PoW, index, and linkage before appending.
    """
    raw_block = request.get_json(force=True)
    if not raw_block:
        return jsonify({"error": "JSON block required."}), 400

    accepted, reason = blockchain.receive_block(raw_block)

    if accepted:
        log.info("Accepted broadcast block #%d", raw_block.get("index"))
        return jsonify({"message": reason, "block_index": raw_block.get("index")}), 201

    # Peer may be ahead by more than one block → trigger full sync
    log.warning("Rejected block: %s — syncing from peers…", reason)
    peer_chains: list[list[dict]] = []
    for peer_url in list(peers):
        try:
            resp = requests.get(f"{peer_url.rstrip('/')}/chain", timeout=5)
            if resp.status_code == 200:
                peer_chains.append(resp.json()["chain"])
        except requests.RequestException:
            pass
    blockchain.resolve_conflicts(peer_chains)
    return jsonify({"message": f"Block rejected: {reason}. Resolve triggered."}), 409


@app.route("/will/status/<testator_id>", methods=["GET"])
def will_status(testator_id: str):
    """
    GET /will/status/<testator_id>

    Returns all transactions across the chain where testator_id matches.
    """
    results = []
    for block in blockchain.chain:
        for tx in block.transactions:
            if tx.get("testator_id", "").upper() == testator_id.upper():
                results.append({
                    "block_index": block.index,
                    "block_hash":  block.hash,
                    "mined_at":    block.timestamp,
                    "transaction": tx,
                })

    if not results:
        return jsonify({
            "testator_id": testator_id,
            "message":     "No transactions found for this testator.",
        }), 404

    return jsonify({
        "testator_id":        testator_id,
        "total_transactions": len(results),
        "records":            results,
    }), 200


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Digital Will Blockchain Node")
    parser.add_argument("--port",    "-p", type=int,    default=5000,         help="HTTP port (default: 5000)")
    parser.add_argument("--node-id", "-n", type=str,    default="NODE_DEFAULT",help="Node identifier")
    parser.add_argument("--peers",         type=str,    nargs="*", default=[], help="Peer URLs to auto-register on startup")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    PORT    = args.port
    NODE_ID = args.node_id
    blockchain = Blockchain(port=PORT)

    log.info("🚀  Node '%s' on port %d | storage: blockchain_%d.json", NODE_ID, PORT, PORT)
    log.info("    Difficulty: hash must start with '%s'", DIFFICULTY_PREFIX)

    # Auto-register peers in background thread if --peers supplied
    if args.peers:
        log.info("    Will auto-register %d peer(s): %s", len(args.peers), args.peers)
        t = threading.Thread(
            target=_auto_register_peers,
            args=(args.peers,),
            daemon=True,
        )
        t.start()

    app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)
