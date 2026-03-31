"""
will_transaction.py
-------------------
Domain model for a digital-will transaction on the blockchain.
"""

from __future__ import annotations

import time
import hashlib
import json
from dataclasses import dataclass, field, asdict
from typing import Optional


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VALID_TRANSACTION_TYPES = {
    "WILL_CREATION",
    "ASSET_TRANSFER",
    "BENEFICIARY_CLAIM",
    "EXECUTOR_APPROVAL",
    "SYSTEM_INIT",           # reserved for the genesis block
}

VALID_ASSET_TYPES = {
    "real_estate",
    "bank_account",
    "crypto_wallet",
    "stocks",
    "N/A",                   # used by SYSTEM_INIT
}

# Required fields per transaction type
_REQUIRED_FIELDS: dict[str, list[str]] = {
    "WILL_CREATION": ["testator_id", "executor_id", "digital_signature"],
    "ASSET_TRANSFER": [
        "testator_id", "beneficiary_id", "asset_id",
        "asset_type", "asset_value", "digital_signature",
    ],
    "BENEFICIARY_CLAIM": [
        "testator_id", "beneficiary_id", "asset_id", "digital_signature",
    ],
    "EXECUTOR_APPROVAL": [
        "testator_id", "executor_id", "asset_id", "digital_signature",
    ],
    "SYSTEM_INIT": [],       # no mandatory fields for genesis
}


# ---------------------------------------------------------------------------
# Dataclass
# ---------------------------------------------------------------------------

@dataclass
class WillTransaction:
    """
    A single will-related transaction.

    Parameters
    ----------
    transaction_type : str
        One of WILL_CREATION | ASSET_TRANSFER | BENEFICIARY_CLAIM |
        EXECUTOR_APPROVAL | SYSTEM_INIT.
    testator_id : str
        ID of the deceased / will-maker.
    executor_id : str
        ID of the lawyer / court-appointed executor.
    beneficiary_id : str
        ID of the beneficiary receiving assets.
    asset_type : str
        One of real_estate | bank_account | crypto_wallet | stocks.
    asset_id : str
        Unique identifier of the asset (e.g. account number, property ID).
    asset_value : str
        Monetary or descriptive value of the asset.
    conditions : str
        Conditions that must be met (e.g. "age>=21", "marriage").
    timestamp : float
        Unix epoch when the transaction was created.
    digital_signature : str
        Cryptographic signature of the issuing party.
    """

    transaction_type: str
    testator_id: str = ""
    executor_id: str = ""
    beneficiary_id: str = ""
    asset_type: str = "N/A"
    asset_id: str = ""
    asset_value: str = ""
    conditions: str = ""
    timestamp: float = field(default_factory=time.time)
    digital_signature: str = ""

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def validate(self) -> tuple[bool, str]:
        """
        Validate the transaction.

        Returns
        -------
        (ok, message) : tuple[bool, str]
            ``(True, "")`` on success;
            ``(False, reason)`` on failure.
        """
        # 1 — transaction type
        if self.transaction_type not in VALID_TRANSACTION_TYPES:
            return False, (
                f"Unknown transaction_type '{self.transaction_type}'. "
                f"Must be one of {VALID_TRANSACTION_TYPES}."
            )

        # 2 — asset type (only when relevant)
        if (
            self.transaction_type in {"ASSET_TRANSFER", "BENEFICIARY_CLAIM"}
            and self.asset_type not in VALID_ASSET_TYPES
        ):
            return False, (
                f"Unknown asset_type '{self.asset_type}'. "
                f"Must be one of {VALID_ASSET_TYPES}."
            )

        # 3 — required fields per type
        for req_field in _REQUIRED_FIELDS.get(self.transaction_type, []):
            if not getattr(self, req_field, ""):
                return False, f"Missing required field '{req_field}' for {self.transaction_type}."

        return True, ""

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dictionary."""
        return {
            "transaction_type": self.transaction_type,
            "testator_id": self.testator_id,
            "executor_id": self.executor_id,
            "beneficiary_id": self.beneficiary_id,
            "asset_type": self.asset_type,
            "asset_id": self.asset_id,
            "asset_value": self.asset_value,
            "conditions": self.conditions,
            "timestamp": self.timestamp,
            "digital_signature": self.digital_signature,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)

    def compute_hash(self) -> str:
        return hashlib.sha256(self.to_json().encode()).hexdigest()

    @classmethod
    def from_dict(cls, d: dict) -> "WillTransaction":
        """Reconstruct a WillTransaction from a dictionary."""
        return cls(
            transaction_type=d.get("transaction_type", ""),
            testator_id=d.get("testator_id", ""),
            executor_id=d.get("executor_id", ""),
            beneficiary_id=d.get("beneficiary_id", ""),
            asset_type=d.get("asset_type", "N/A"),
            asset_id=d.get("asset_id", ""),
            asset_value=d.get("asset_value", ""),
            conditions=d.get("conditions", ""),
            timestamp=d.get("timestamp", time.time()),
            digital_signature=d.get("digital_signature", ""),
        )

    def __repr__(self) -> str:
        return (
            f"WillTransaction(type={self.transaction_type}, "
            f"testator={self.testator_id}, asset={self.asset_id})"
        )
