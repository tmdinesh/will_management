"""
blockchain.py
-------------
Core blockchain for the Digital Will & Asset Inheritance system.

Classes
-------
Block
    Immutable record bundling WillTransactions, mined via Proof-of-Work.
    Valid block hashes start with ``DIFFICULTY_PREFIX`` (``"0000"``).

Blockchain
    Ordered chain of Blocks, persisted to ``blockchain_{port}.json``.
    Storage directory is controlled by the ``BLOCKCHAIN_DATA_DIR`` env var
    (default: current directory). Inside Docker, set to ``/app/data``.
    Genesis block is hardcoded and deterministic across all nodes.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import List, Optional

# Directory where blockchain_<port>.json files are written.
# Override with the BLOCKCHAIN_DATA_DIR environment variable.
_DATA_DIR = os.environ.get("BLOCKCHAIN_DATA_DIR", ".")

from will_transaction import WillTransaction

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DIFFICULTY_PREFIX = "0000"          # PoW target — hash must start with this


# ---------------------------------------------------------------------------
# Block
# ---------------------------------------------------------------------------

class Block:
    """A single block in the will-management blockchain."""

    def __init__(
        self,
        index: int,
        transactions: List[dict],   # list of WillTransaction.to_dict()
        previous_hash: str,
        timestamp: Optional[float] = None,
        nonce: int = 0,
    ):
        self.index = index
        self.transactions = transactions        # stored as plain dicts
        self.previous_hash = previous_hash
        self.timestamp = timestamp if timestamp is not None else time.time()
        self.nonce = nonce
        # hash is computed after mining; caller sets it
        self.hash: str = ""

    # ------------------------------------------------------------------
    # Hashing
    # ------------------------------------------------------------------

    def _header_dict(self) -> dict:
        """Canonical header dict — nonce must already be set on self."""
        return {
            "index": self.index,
            "previous_hash": self.previous_hash,
            "timestamp": self.timestamp,
            "transactions": self.transactions,
            "nonce": self.nonce,
        }

    def compute_hash(self) -> str:
        """Return SHA-256 of the canonical header (nonce included)."""
        raw = json.dumps(self._header_dict(), sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "previous_hash": self.previous_hash,
            "timestamp": self.timestamp,
            "transactions": self.transactions,
            "nonce": self.nonce,
            "hash": self.hash,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Block":
        b = cls(
            index=d["index"],
            transactions=d["transactions"],
            previous_hash=d["previous_hash"],
            timestamp=d["timestamp"],
            nonce=d["nonce"],
        )
        b.hash = d["hash"]
        return b

    def __repr__(self) -> str:
        return (
            f"Block(#{self.index}, txs={len(self.transactions)}, "
            f"hash={self.hash[:12]}…)"
        )


# ---------------------------------------------------------------------------
# Blockchain
# ---------------------------------------------------------------------------

class Blockchain:
    """
    Append-only chain of Block objects for will management.

    Parameters
    ----------
    port : int
        The node's HTTP port — used to name the JSON storage file
        ``blockchain_{port}.json``.
    """

    # ------------------------------------------------------------------
    # Genesis block seed (identical across all nodes)
    # ------------------------------------------------------------------

    _GENESIS_TX = WillTransaction(
        transaction_type="SYSTEM_INIT",
        testator_id="SYSTEM",
        executor_id="SYSTEM",
        beneficiary_id="SYSTEM",
        asset_type="N/A",
        asset_id="GENESIS",
        asset_value="0",
        conditions="GENESIS_BLOCK",
        timestamp=0.0,              # fixed → deterministic hash
        digital_signature="GENESIS_SIGNATURE_SHA256_WILL_MGMT_2024",
    )

    def __init__(self, port: int = 5000):
        self.port = port
        # Ensure the data directory exists (no-op if already present)
        os.makedirs(_DATA_DIR, exist_ok=True)
        self.storage_file = os.path.join(_DATA_DIR, f"blockchain_{port}.json")
        self.chain: List[Block] = []
        self.pending_transactions: List[dict] = []

        # Try to load existing chain from disk, otherwise start fresh
        if not self._load_from_disk():
            self._init_genesis()
            self._save_to_disk()

    # ------------------------------------------------------------------
    # Genesis
    # ------------------------------------------------------------------

    def _init_genesis(self) -> None:
        """Create and mine the deterministic genesis block."""
        print("⛓  Initialising genesis block …", flush=True)
        genesis = Block(
            index=0,
            transactions=[self._GENESIS_TX.to_dict()],
            previous_hash="0" * 64,
            timestamp=0.0,      # fixed — guarantees identical genesis hash
        )
        genesis = self._mine_block_obj(genesis)
        self.chain.append(genesis)
        print(f"   Genesis hash: {genesis.hash}\n", flush=True)

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _save_to_disk(self) -> None:
        """Persist the current chain to ``blockchain_{port}.json``."""
        data = {
            "port": self.port,
            "chain": [b.to_dict() for b in self.chain],
        }
        with open(self.storage_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def _load_from_disk(self) -> bool:
        """
        Load chain from ``blockchain_{port}.json`` if it exists.

        Returns
        -------
        bool
            True if loaded successfully, False otherwise.
        """
        if not os.path.exists(self.storage_file):
            return False
        try:
            with open(self.storage_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.chain = [Block.from_dict(b) for b in data["chain"]]
            print(f"   Loaded {len(self.chain)} blocks from {self.storage_file}")
            return True
        except Exception as e:
            print(f"   [WARN] Could not load {self.storage_file}: {e}")
            return False

    # ------------------------------------------------------------------
    # Transactions
    # ------------------------------------------------------------------

    def add_transaction(self, tx: WillTransaction) -> int:
        """
        Add a validated WillTransaction to the pending pool.

        Returns
        -------
        int
            Index of the next block that will include this transaction.
        """
        self.pending_transactions.append(tx.to_dict())
        return self.last_block.index + 1

    # ------------------------------------------------------------------
    # Mining  (Proof-of-Work)
    # ------------------------------------------------------------------

    @staticmethod
    def _mine_block_obj(block: Block) -> Block:
        """
        Find the nonce so ``block.compute_hash()`` starts with
        ``DIFFICULTY_PREFIX`` (``"0000"``).

        Mutates *block* in-place, sets ``block.nonce`` and ``block.hash``,
        then returns the block.
        """
        block.nonce = 0
        candidate_hash = block.compute_hash()
        while not candidate_hash.startswith(DIFFICULTY_PREFIX):
            block.nonce += 1
            candidate_hash = block.compute_hash()
        block.hash = candidate_hash
        return block

    def mine_block(self, miner_id: str) -> Block:
        """
        Bundle pending transactions into a new block, run PoW, append to
        chain, persist to disk, and clear pending pool.

        A miner-reward transaction is prepended automatically.

        Parameters
        ----------
        miner_id : str
            Node/miner identifier recorded in the coinbase transaction.

        Returns
        -------
        Block
            The freshly mined block.
        """
        # Miner coinbase entry (no financial value — just an audit record)
        miner_tx = WillTransaction(
            transaction_type="EXECUTOR_APPROVAL",
            testator_id="SYSTEM",
            executor_id=miner_id,
            asset_id="MINING_REWARD",
            digital_signature=f"MINER_{miner_id}",
        )
        transactions = [miner_tx.to_dict()] + list(self.pending_transactions)

        print(
            f"  ⛏  Mining block #{len(self.chain)} "
            f"({len(transactions)} tx) …",
            end=" ",
            flush=True,
        )
        t0 = time.time()

        new_block = Block(
            index=len(self.chain),
            transactions=transactions,
            previous_hash=self.last_block.hash,
        )
        new_block = self._mine_block_obj(new_block)

        elapsed = time.time() - t0
        print(
            f"done  nonce={new_block.nonce}  "
            f"hash={new_block.hash[:16]}…  ({elapsed:.2f}s)"
        )

        self.chain.append(new_block)
        self.pending_transactions = []     # clear pool
        self._save_to_disk()
        return new_block

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def is_chain_valid(self, chain: Optional[List[Block]] = None) -> bool:
        """
        Validate a chain (defaults to self.chain).

        Checks per block
        ----------------
        1. Stored hash == recomputed hash  (tamper detection)
        2. Hash starts with DIFFICULTY_PREFIX  (PoW was actually done)
        3. previous_hash == preceding block's hash  (linkage)

        Returns
        -------
        bool
        """
        chain = chain or self.chain
        for i, block in enumerate(chain):
            # 1 — hash integrity
            recomputed = block.compute_hash()
            if block.hash != recomputed:
                return False
            # 2 — PoW satisfied
            if not block.hash.startswith(DIFFICULTY_PREFIX):
                return False
            # 3 — linkage (skip genesis)
            if i > 0 and block.previous_hash != chain[i - 1].hash:
                return False
        return True

    # ------------------------------------------------------------------
    # Conflict resolution (longest valid chain wins)
    # ------------------------------------------------------------------

    def resolve_conflicts(self, peer_chains: List[List[dict]]) -> bool:
        """
        Replace the local chain with the longest valid chain found among
        *peer_chains* (classic Nakamoto consensus).

        Parameters
        ----------
        peer_chains : list[list[dict]]
            Each element is a raw chain received from a peer's ``/chain``
            endpoint (list of serialised Block dicts).

        Returns
        -------
        bool
            ``True`` if the chain was replaced, ``False`` otherwise.
        """
        best_length = len(self.chain)
        new_chain: Optional[List[Block]] = None

        for raw_chain in peer_chains:
            candidate = [Block.from_dict(b) for b in raw_chain]
            if len(candidate) > best_length and self.is_chain_valid(candidate):
                best_length = len(candidate)
                new_chain = candidate

        if new_chain is not None:
            self.chain = new_chain
            self._save_to_disk()
            return True
        return False

    # ------------------------------------------------------------------
    # Receive a broadcast block
    # ------------------------------------------------------------------

    def receive_block(self, raw_block: dict) -> tuple[bool, str]:
        """
        Accept a block broadcast from a peer, verify its hash and linkage,
        and append if valid.

        Parameters
        ----------
        raw_block : dict
            Serialised block dict (from peer's ``/blocks/receive``).

        Returns
        -------
        (accepted, reason) : tuple[bool, str]
        """
        block = Block.from_dict(raw_block)

        # Verify hash integrity
        if block.hash != block.compute_hash():
            return False, "Hash mismatch — block may be tampered."

        # Verify PoW
        if not block.hash.startswith(DIFFICULTY_PREFIX):
            return False, f"Hash does not meet difficulty '{DIFFICULTY_PREFIX}'."

        # Verify linkage
        if block.previous_hash != self.last_block.hash:
            return False, (
                f"previous_hash mismatch — expected {self.last_block.hash[:12]}…"
            )

        # Verify index
        if block.index != len(self.chain):
            return False, (
                f"Index mismatch — expected {len(self.chain)}, got {block.index}."
            )

        self.chain.append(block)
        self._save_to_disk()
        return True, "Block accepted."

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @property
    def last_block(self) -> Block:
        return self.chain[-1]

    def __len__(self) -> int:
        return len(self.chain)

    def __repr__(self) -> str:
        return f"Blockchain(port={self.port}, blocks={len(self.chain)})"
