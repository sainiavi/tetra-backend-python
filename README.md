# Hyperliquid Python Bridge

FastAPI microservice that wraps the official Hyperliquid endpoints (matching the Python SDK behaviour) and exposes a thin REST API for the Next.js app. Run it locally or deploy alongside the frontend so browser code never handles private keys.

## Features
- `/markets`, `/candles`, `/orderbook`, `/clearinghouse/{address}` – read-only endpoints backed by `https://api.hyperliquid.xyz`.
- `/orders` – server-side signing via `eth-account`, mirroring the Python SDK order flow.
- Optional bearer authentication with `HL_BRIDGE_API_KEY`.

## Setup

```bash
cd bridge
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# configure environment
export HL_AGENT_PRIVATE_KEY=0xabc...          # required for /orders
export HL_AGENT_WALLET_ADDRESS=0xabc...       # optional
export HL_VAULT_ADDRESS=0xvault...            # optional
export HL_TESTNET=true                        # route to testnet
export HL_BRIDGE_API_KEY=local-bridge-secret  # optional but recommended

uvicorn bridge.app:app --reload --port 8787
```

Expose the following HTTP contract to the frontend or Node proxy:

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Returns health + network info |
| `GET` | `/markets` | Universe + mids |
| `GET` | `/orderbook?coin=BTC&depth=20` | Level 2 snapshot |
| `GET` | `/candles?coin=BTC&interval=15m&limit=200` | Cannonical candles |
| `GET` | `/clearinghouse/{address}` | Portfolio + PnL for an address |
| `POST` | `/orders` | Submit limit/IOC order payload (same schema as TS client) |

Set `HL_BRIDGE_URL` (and matching `HL_BRIDGE_API_KEY`) in the Next.js environment so the existing API routes forward requests to this service.
