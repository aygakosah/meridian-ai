"""Primer C/D: a tiny HTTP API over the late-shipment logic.

Run it:   uv run fastapi dev primer/api.py
Then open http://127.0.0.1:8000/docs
"""

import asyncio
from datetime import date
from typing import Annotated

from fastapi import FastAPI, Query
from pydantic import BaseModel

from primer.shipping import Shipment, days_late, late_shipments

app = FastAPI(title="Meridian primer API")

# Fake "database" for now. Week 5 replaces this with Postgres.
SHIPMENTS = [
    Shipment("ORD-1", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 15)),
    Shipment("ORD-2", promised_date=date(2026, 12, 10)),
    Shipment("ORD-3", promised_date=date(2026, 12, 10), delivered_date=date(2026, 12, 9)),
    Shipment("ORD-4", promised_date=date(2026, 12, 18)),
]


class LateShipmentOut(BaseModel):
    """The response shape. Pydantic validates it and FastAPI documents it."""

    order_id: str
    days_late: int


class HealthOut(BaseModel):
    status: str


@app.get("/health")
async def health() -> HealthOut:
    """Load balancers and Container Apps call this to check the app is alive."""
    return HealthOut(status="ok")


@app.get("/shipments/late")
async def get_late_shipments(
    today: Annotated[date, Query(description="Report date, e.g. 2026-12-20")],
) -> list[LateShipmentOut]:
    late = late_shipments(SHIPMENTS, today)
    return [LateShipmentOut(order_id=s.order_id, days_late=days_late(s, today)) for s in late]


async def fake_carrier_lookup(order_id: str) -> str:
    """Stands in for a slow network call (a carrier API, or later an LLM call)."""
    await asyncio.sleep(1)  # while waiting, the server is free to do other work
    return f"{order_id}: in transit"


@app.get("/shipments/status")
async def get_statuses() -> dict[str, list[str] | float]:
    """Look up 4 orders concurrently: takes ~1 second, not ~4."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    results = await asyncio.gather(*(fake_carrier_lookup(s.order_id) for s in SHIPMENTS))
    return {"statuses": list(results), "seconds": round(loop.time() - start, 2)}
