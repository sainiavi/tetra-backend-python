from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, PositiveFloat, validator


class OrderSide(str, Enum):
    LONG = "long"
    SHORT = "short"


class OrderType(str, Enum):
    LIMIT = "limit"
    MARKET = "market"


class TimeInForce(str, Enum):
    GTC = "Gtc"
    IOC = "Ioc"
    ALO = "Alo"


class OrderPayload(BaseModel):
    coin: str = Field(..., description="Perp symbol without suffix, e.g. BTC")
    size: PositiveFloat
    price: Optional[PositiveFloat] = Field(
        None, description="Required for limit orders"
    )
    referencePrice: Optional[PositiveFloat] = Field(
        None, description="Used to compute IOC slippage barriers"
    )
    side: OrderSide
    type: OrderType = OrderType.LIMIT
    tif: TimeInForce = TimeInForce.GTC
    reduceOnly: bool = False
    slippageBps: int = Field(50, ge=1, le=500)

    @validator("price", always=True)
    def validate_price(cls, value, values):
        if values.get("type") == OrderType.LIMIT and value is None:
            raise ValueError("price is required for limit orders")
        return value
