import threading
import time
from typing import Any, Dict, Optional

from eth_account import Account
from eth_account.messages import encode_typed_data
from eth_utils import keccak
import msgpack


PHANTOM_DOMAIN = {
    "name": "Exchange",
    "version": "1",
    "chainId": 1337,
    "verifyingContract": "0x0000000000000000000000000000000000000000",
}

AGENT_TYPES = {
    "Agent": [
        {"name": "source", "type": "string"},
        {"name": "connectionId", "type": "bytes32"},
    ]
}


def remove_trailing_zeros(value: str) -> str:
    if "." not in value:
        return "0" if value == "-0" else value
    normalized = value.rstrip("0").rstrip(".")
    return "0" if normalized in {"", "-0"} else normalized


def normalize_trailing_zeros(obj: Any) -> Any:
    if isinstance(obj, list):
        return [normalize_trailing_zeros(item) for item in obj]
    if isinstance(obj, dict):
        normalized = {}
        for key, value in obj.items():
            normalized[key] = normalize_trailing_zeros(value)
            if key in {"p", "s"} and isinstance(value, str):
                normalized[key] = remove_trailing_zeros(value)
        return normalized
    return obj


class HyperliquidSigner:
    def __init__(
        self,
        private_key: str,
        is_mainnet: bool,
        vault_address: Optional[str] = None,
    ):
        self.account = Account.from_key(private_key)
        self.address = self.account.address
        self.is_mainnet = is_mainnet
        self.vault_address = vault_address
        self._lock = threading.Lock()
        self._last_nonce_ms = 0
        self._nonce_counter = 0

    def next_nonce(self) -> int:
        with self._lock:
            now = int(time.time() * 1000)
            if now == self._last_nonce_ms:
                self._nonce_counter += 1
            else:
                self._nonce_counter = 0
                self._last_nonce_ms = now
            return now * 1000 + self._nonce_counter

    def sign_action(self, action: Dict[str, Any], nonce: int) -> Dict[str, Any]:
        normalized_action = normalize_trailing_zeros(action)
        packed = msgpack.packb(normalized_action, use_bin_type=True)

        suffix = nonce.to_bytes(8, "big")
        if self.vault_address:
            suffix += b"\x01" + bytes.fromhex(self.vault_address[2:])
        else:
            suffix += b"\x00"

        digest = packed + suffix
        hash_hex = "0x" + keccak(digest).hex()

        message = {
            "source": "a" if self.is_mainnet else "b",
            "connectionId": hash_hex,
        }

        typed_data = {
            "domain": PHANTOM_DOMAIN,
            "types": AGENT_TYPES,
            "primaryType": "Agent",
            "message": message,
        }

        signable = encode_typed_data(typed_data)
        signed = Account.sign_message(signable, self.account.key)
        return {"r": hex(signed.r), "s": hex(signed.s), "v": signed.v}
