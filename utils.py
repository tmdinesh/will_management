"""
utils.py
--------
Shared cryptographic and serialisation helpers for the will-management
blockchain.
"""

import hashlib
import json
from typing import Any


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

def compute_sha256(data: str) -> str:
    """Return the SHA-256 hex-digest of *data* (a UTF-8 string)."""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def hash_dict(d: dict) -> str:
    """
    Deterministically hash a dictionary by first serialising it to
    sorted-key JSON, then passing it through SHA-256.
    """
    canonical = json.dumps(d, sort_keys=True, default=str)
    return compute_sha256(canonical)


# ---------------------------------------------------------------------------
# Proof-of-Work
# ---------------------------------------------------------------------------

DIFFICULTY_PREFIX = "0000"        # Hash must start with these characters


def meets_difficulty(hash_value: str, prefix: str = DIFFICULTY_PREFIX) -> bool:
    """Return True if *hash_value* satisfies the required difficulty."""
    return hash_value.startswith(prefix)


def proof_of_work(block_dict: dict, prefix: str = DIFFICULTY_PREFIX) -> tuple[int, str]:
    """
    Simple PoW: increment *nonce* until the block's SHA-256 starts with
    *prefix*.

    Parameters
    ----------
    block_dict : dict
        The block data **without** 'nonce' and 'hash' keys (they are
        injected here during the search).
    prefix : str
        Required leading characters of the valid hash (default ``"0000"``).

    Returns
    -------
    (nonce, hash_value) : tuple[int, str]
        The winning nonce and the corresponding hash.
    """
    nonce = 0
    while True:
        candidate = dict(block_dict)   # shallow copy
        candidate["nonce"] = nonce
        hash_value = hash_dict(candidate)
        if meets_difficulty(hash_value, prefix):
            return nonce, hash_value
        nonce += 1


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

def pretty_json(obj: Any) -> str:
    """Return a pretty-printed JSON string for display purposes."""
    return json.dumps(obj, indent=2, default=str)
