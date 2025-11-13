import os
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from .hyperliquid_client import HyperliquidClient
from .schemas import OrderPayload
import time


load_dotenv()

BRIDGE_API_KEY = os.getenv("HL_BRIDGE_API_KEY")

app = FastAPI(title="Hyperliquid Python Bridge", version="0.1.0")
client = HyperliquidClient()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def authorize(request: Request):
    if not BRIDGE_API_KEY:
        return
    auth = request.headers.get("Authorization")
    if auth != f"Bearer {BRIDGE_API_KEY}":
        raise HTTPException(status_code=401, detail="Invalid bridge API key.")


@app.get("/health")
def health_check():
    return client.health()


@app.get("/markets")
async def markets(_: Optional[Request] = Depends(authorize)):
    try:
        return await run_in_threadpool(client.get_markets)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/clearinghouse/{address}")
async def clearinghouse(address: str, _: Optional[Request] = Depends(authorize)):
    try:
        return await run_in_threadpool(client.get_clearinghouse_state, address)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/candles")
async def candles(
    coin: str = Query(..., min_length=1),
    interval: str = Query("15m"),
    limit: int = Query(200, ge=1, le=500),
    _: Optional[Request] = Depends(authorize),
):
    try:
        return await run_in_threadpool(client.get_candles, coin, interval, limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/orderbook")
async def orderbook(
    coin: str = Query(..., min_length=1),
    depth: int = Query(20, ge=1, le=100),
    _: Optional[Request] = Depends(authorize),
):
    try:
        return await run_in_threadpool(client.get_orderbook, coin, depth)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/orders")
async def place_order(payload: OrderPayload, _: Optional[Request] = Depends(authorize)):
    try:
        response = await run_in_threadpool(client.place_order, payload)
        return {"status": "submitted", "response": response}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/orders/signed")
async def submit_signed_order(payload: dict, _: Optional[Request] = Depends(authorize)):
    try:
        response = await run_in_threadpool(client.submit_signed_order, payload)
        return {"status": "submitted", "response": response}
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/open-orders/{address}")
async def open_orders(
    address: str,
    frontend: bool = Query(True),
    dex: str = Query(""),
    _: Optional[Request] = Depends(authorize),
):
    try:
        return await run_in_threadpool(client.get_open_orders, address, frontend, dex)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/historical-orders/{address}")
async def historical_orders(address: str, _: Optional[Request] = Depends(authorize)):
    try:
        return await run_in_threadpool(client.get_historical_orders, address)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/fills/{address}")
async def fills(
    address: str,
    startTime: Optional[int] = Query(None),
    endTime: Optional[int] = Query(None),
    aggregate: bool = Query(False),
    _: Optional[Request] = Depends(authorize),
):
    try:
        if startTime is not None:
            return await run_in_threadpool(
                client.get_user_fills_by_time, address, startTime, endTime, aggregate
            )
        return await run_in_threadpool(client.get_user_fills, address, aggregate)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/funding/{address}")
async def funding_history(
    address: str,
    startTime: Optional[int] = Query(None),
    endTime: Optional[int] = Query(None),
    _: Optional[Request] = Depends(authorize),
):
    try:
        default_start = int(time.time() * 1000) - 7 * 24 * 3600 * 1000
        start = default_start if startTime is None else startTime
        return await run_in_threadpool(client.get_user_funding, address, start, endTime)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/twap-fills/{address}")
async def twap_fills(address: str, _: Optional[Request] = Depends(authorize)):
    try:
        return await run_in_threadpool(client.get_user_twap_fills, address)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/trades")
async def recent_trades(
    coin: str = Query(..., min_length=2),
    limit: int = Query(100, ge=1, le=200),
    _: Optional[Request] = Depends(authorize),
):
    try:
        return await run_in_threadpool(client.get_recent_trades, coin, limit)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
