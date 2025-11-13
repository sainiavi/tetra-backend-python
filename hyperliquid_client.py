import os
import time
from typing import Any, Dict, List, Optional

import requests

from .schemas import OrderPayload, OrderSide, OrderType
from .signer import HyperliquidSigner, remove_trailing_zeros


INFO_PATH = "/info"
EXCHANGE_PATH = "/exchange"
DEFAULT_TIMEOUT = 15


class HyperliquidClient:
    def __init__(self) -> None:
        self.testnet = os.getenv("HL_TESTNET", "false").lower() == "true"
        self.base_url = (
            "https://api.hyperliquid-testnet.xyz"
            if self.testnet
            else "https://api.hyperliquid.xyz"
        )
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})
        self.asset_indexes: Dict[str, int] = {}
        self.exchange_to_internal: Dict[str, str] = {}
        self.asset_refresh_seconds = int(os.getenv("HL_ASSET_REFRESH_SECONDS", "300"))
        self.last_asset_refresh = 0.0

        private_key = os.getenv("HL_AGENT_PRIVATE_KEY")
        wallet_address = os.getenv("HL_AGENT_WALLET_ADDRESS")
        vault_address = os.getenv("HL_VAULT_ADDRESS")

        self.signer: Optional[HyperliquidSigner] = None
        if private_key:
            self.signer = HyperliquidSigner(private_key, not self.testnet, vault_address)
            wallet_address = wallet_address or self.signer.address
        self.wallet_address = wallet_address

    # ------------------------- public methods -------------------------
    def health(self) -> Dict[str, Any]:
        return {
            "status": "ok",
            "network": "testnet" if self.testnet else "mainnet",
            "authenticated": bool(self.signer),
        }

    def get_markets(self) -> Dict[str, Any]:
        payload = self._info({"type": "metaAndAssetCtxs"})
        if isinstance(payload, list):
            meta = payload[0] if payload else {}
            ctxs = payload[1] if len(payload) > 1 else []
        elif isinstance(payload, dict):
            meta = payload
            ctxs = payload.get("assetCtxs") or []
        else:
            meta = {}
            ctxs = []

        universe = meta.get("universe", [])
        mids_numeric: Dict[str, float] = {}
        markets = []

        for idx, asset in enumerate(universe):
            ctx = ctxs[idx] if idx < len(ctxs) else {}
            display = f"{asset['name']}-PERP"
            mark_px = self._to_float(ctx.get("markPx") or ctx.get("midPx"))
            prev_day = self._to_float(ctx.get("prevDayPx"))
            change_abs = mark_px - prev_day if prev_day else 0.0
            change_pct = (change_abs / prev_day * 100) if prev_day else 0.0

            mids_numeric[display] = mark_px
            markets.append(
                {
                    "id": display,
                    "assetIndex": idx,
                    "coin": asset["name"],
                    "price": mark_px,
                    "prevDayPrice": prev_day,
                    "priceChange24h": change_abs,
                    "change24hPercent": change_pct,
                    "volume24hBase": self._to_float(ctx.get("dayBaseVlm")),
                    "volume24hUsd": self._to_float(ctx.get("dayNtlVlm")),
                    "openInterest": self._to_float(ctx.get("openInterest")),
                    "fundingRate": self._to_float(ctx.get("funding")),
                    "oraclePrice": self._to_float(ctx.get("oraclePx")),
                    "maxLeverage": asset.get("maxLeverage"),
                    "szDecimals": asset.get("szDecimals"),
                    "onlyIsolated": asset.get("onlyIsolated", False),
                    "isDelisted": asset.get("isDelisted", False),
                }
            )

        filtered = [row for row in markets]
        return {
            "markets": filtered,
            "mids": mids_numeric,
            "updatedAt": int(time.time() * 1000),
        }

    def get_clearinghouse_state(self, address: str) -> Dict[str, Any]:
        state = self._info({"type": "clearinghouseState", "user": address.lower()})
        if not state:
            return {"state": None, "positions": [], "totals": None, "timestamp": int(time.time() * 1000)}

        total_unrealized = 0.0
        positions = []
        for asset in state.get("assetPositions", []) or []:
            position = asset.get("position", {})
            size = float(position.get("szi") or 0)
            position_value = float(position.get("positionValue") or 0)
            mark_px = abs(position_value / size) if size else 0
            unrealized = float(position.get("unrealizedPnl") or 0)
            total_unrealized += unrealized
            positions.append(
                {
                    "coin": position.get("coin", "").replace("-PERP", ""),
                    "side": "long" if size >= 0 else "short",
                    "size": size,
                    "entryPx": float(position.get("entryPx") or 0),
                    "markPx": mark_px,
                    "liquidationPx": float(position.get("liquidationPx") or 0),
                    "leverage": position.get("leverage", {}).get("value") or 0,
                    "unrealizedPnl": unrealized,
                    "marginUsed": float(position.get("marginUsed") or 0),
                    "returnOnEquity": float(position.get("returnOnEquity") or 0),
                }
            )

        margin_summary = state.get(
            "marginSummary",
            {"accountValue": "0", "totalMarginUsed": "0", "totalNtlPos": "0", "totalRawUsd": "0"},
        )
        totals = {
            "accountValue": float(margin_summary.get("accountValue") or 0),
            "marginUsed": float(margin_summary.get("totalMarginUsed") or 0),
            "notional": float(margin_summary.get("totalNtlPos") or 0),
            "withdrawable": float(state.get("withdrawable") or 0),
            "totalUnrealizedPnl": total_unrealized,
        }

        return {"state": state, "positions": positions, "totals": totals, "timestamp": int(time.time() * 1000)}

    def get_candles(self, coin: str, interval: str, limit: int) -> Dict[str, Any]:
        candle_symbol = self._base_symbol(coin)
        seconds = self._interval_to_seconds(interval)
        end = int(time.time() * 1000)
        start = end - seconds * limit * 1000
        payload = {
            "type": "candleSnapshot",
            "req": {"coin": candle_symbol, "interval": interval, "startTime": start, "endTime": end},
        }
        raw = self._info(payload) or []
        candles = []
        for candle in sorted(raw, key=lambda c: c.get("t", 0)):
            candles.append(
                {
                    "time": int(candle.get("t", 0) / 1000),
                    "open": candle.get("o"),
                    "high": candle.get("h"),
                    "low": candle.get("l"),
                    "close": candle.get("c"),
                    "volume": candle.get("v"),
                }
            )

        return {"candles": candles, "metadata": {"coin": coin, "interval": interval, "startTime": start, "endTime": end}}

    def get_orderbook(self, coin: str, depth: int) -> Dict[str, Any]:
        l2_symbol = self._base_symbol(coin)
        book = self._info({"type": "l2Book", "coin": l2_symbol, "nSigFigs": 5}) or {}
        levels = book.get("levels") or [[], []]
        bids = self._normalize_levels(levels[0], depth)
        asks = self._normalize_levels(levels[1], depth)
        return {"coin": coin, "bids": bids, "asks": asks, "updatedAt": book.get("time")}

    def place_order(self, payload: OrderPayload) -> Dict[str, Any]:
        if not self.signer:
            raise RuntimeError("Bridge running in read-only mode (missing HL_AGENT_PRIVATE_KEY).")

        internal = self._internal_symbol(payload.coin)
        asset_index = self._asset_index(internal)
        limit_px = payload.price
        if payload.type == OrderType.MARKET:
            limit_px = self._apply_slippage(
                payload.referencePrice or payload.price,
                payload.slippageBps,
                payload.side == OrderSide.LONG,
            )
        if not limit_px or limit_px <= 0:
            raise RuntimeError("Unable to determine execution price.")

        order_wire = {
            "a": asset_index,
            "b": payload.side == OrderSide.LONG,
            "p": self._format_decimal(limit_px),
            "s": self._format_decimal(payload.size),
            "r": payload.reduceOnly,
            "t": {"limit": {"tif": payload.tif.value}},
        }

        action = {"type": "order", "orders": [order_wire], "grouping": "na"}
        nonce = self.signer.next_nonce()
        signature = self.signer.sign_action(action, nonce)

        exchange_payload: Dict[str, Any] = {"action": action, "nonce": nonce, "signature": signature}
        if self.signer.vault_address:
            exchange_payload["vaultAddress"] = self.signer.vault_address

        response = self._post(EXCHANGE_PATH, exchange_payload)
        if response.status_code >= 400:
            raise RuntimeError(f"Exchange error: {response.text}")
        return response.json()

    def submit_signed_order(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise RuntimeError("Signed order payload must be an object.")
        if "action" not in payload or "nonce" not in payload or "signature" not in payload:
            raise RuntimeError("Signed order payload missing required fields.")
        response = self._post(EXCHANGE_PATH, payload)
        if response.status_code >= 400:
            raise RuntimeError(f"Exchange error: {response.text}")
        return response.json()

    def get_open_orders(self, address: str, frontend: bool = True, dex: str = "") -> Any:
        payload = {
            "type": "frontendOpenOrders" if frontend else "openOrders",
            "user": self._normalize_address(address),
            "dex": dex,
        }
        return self._info(payload)

    def get_historical_orders(self, address: str) -> Any:
        payload = {"type": "historicalOrders", "user": self._normalize_address(address)}
        return self._info(payload)

    def get_user_fills(self, address: str, aggregate_by_time: bool = False) -> Any:
        payload = {
            "type": "userFills",
            "user": self._normalize_address(address),
            "aggregateByTime": aggregate_by_time,
        }
        return self._info(payload)

    def get_user_fills_by_time(
        self,
        address: str,
        start_time: int,
        end_time: Optional[int] = None,
        aggregate_by_time: bool = False,
    ) -> Any:
        payload: Dict[str, Any] = {
            "type": "userFillsByTime",
            "user": self._normalize_address(address),
            "startTime": start_time,
            "aggregateByTime": aggregate_by_time,
        }
        if end_time:
            payload["endTime"] = end_time
        return self._info(payload)

    def get_user_funding(self, address: str, start_time: int, end_time: Optional[int] = None) -> Any:
        payload: Dict[str, Any] = {
            "type": "userFunding",
            "user": self._normalize_address(address),
            "startTime": start_time,
        }
        if end_time:
            payload["endTime"] = end_time
        return self._info(payload)

    def get_user_twap_fills(self, address: str) -> Any:
        payload = {"type": "userTwapSliceFills", "user": self._normalize_address(address)}
        return self._info(payload)

    def get_recent_trades(self, coin: str, limit: int = 100) -> Any:
        payload = {
            "type": "recentTrades",
            "coin": self._base_symbol(coin),
            "n": max(1, min(limit, 200)),
        }
        return self._info(payload)

    # ------------------------- internal helpers -----------------------
    def _info(self, payload: Dict[str, Any]) -> Any:
        response = self._post(INFO_PATH, payload)
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and "error" in data:
            raise RuntimeError(data["error"])
        return data

    def _post(self, path: str, payload: Dict[str, Any]) -> requests.Response:
        try:
            return self.session.post(self.base_url + path, json=payload, timeout=DEFAULT_TIMEOUT)
        except requests.RequestException as exc:
            raise RuntimeError(f"Hyperliquid request error: {exc}") from exc

    def _internal_symbol(self, coin: str) -> str:
        coin = coin.upper()
        if coin.endswith("-PERP"):
            return coin
        return f"{coin}-PERP"

    def _asset_index(self, internal_symbol: str) -> int:
        now = time.time()
        if (
            internal_symbol not in self.asset_indexes
            or now - self.last_asset_refresh > self.asset_refresh_seconds
        ):
            self._refresh_asset_maps()
        if internal_symbol not in self.asset_indexes:
            raise RuntimeError(f"Unknown asset {internal_symbol}")
        return self.asset_indexes[internal_symbol]

    def _refresh_asset_maps(self) -> None:
        response = self._info({"type": "metaAndAssetCtxs"})
        universe: Optional[List[Dict[str, Any]]] = None
        if isinstance(response, list) and response:
            universe = response[0].get("universe")
        elif isinstance(response, dict):
            universe = response.get("universe")
        if not universe:
            raise RuntimeError("Unable to refresh asset universe.")

        self.asset_indexes.clear()
        self.exchange_to_internal.clear()
        for idx, asset in enumerate(universe):
            name = asset.get("name")
            if not name:
                continue
            internal = f"{name}-PERP"
            self.asset_indexes[internal] = idx
            self.exchange_to_internal[name] = internal
        self.last_asset_refresh = time.time()

    @staticmethod
    def _base_symbol(coin: str) -> str:
        symbol = coin.upper()
        if symbol.endswith("-PERP") or symbol.endswith("-SPOT"):
            return symbol.split("-")[0]
        return symbol

    @staticmethod
    def _format_decimal(value: float, precision: int = 8) -> str:
        formatted = f"{value:.{precision}f}"
        return remove_trailing_zeros(formatted)

    @staticmethod
    def _normalize_levels(levels: List[Any], depth: int) -> List[Dict[str, float]]:
        normalized = []
        for level in levels[:depth]:
            if isinstance(level, dict):
                price = float(level.get("px") or 0)
                size = float(level.get("sz") or 0)
                count = int(level.get("n") or 0)
            elif isinstance(level, list) and len(level) >= 3:
                price = float(level[0])
                size = float(level[1])
                count = int(level[2])
            else:
                continue
            normalized.append({"price": price, "size": size, "count": count})
        return normalized

    @staticmethod
    def _interval_to_seconds(interval: str) -> int:
        mapping = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
        return mapping.get(interval, 900)

    @staticmethod
    def _apply_slippage(reference: Optional[float], slippage_bps: int, is_buy: bool) -> Optional[float]:
        if not reference:
            return None
        delta = reference * (slippage_bps / 10_000)
        return reference + delta if is_buy else reference - delta

    @staticmethod
    def _normalize_address(address: str) -> str:
        normalized = address.lower()
        if not normalized.startswith("0x") or len(normalized) != 42:
            raise RuntimeError("Invalid address format.")
        return normalized

    @staticmethod
    def _to_float(value: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
