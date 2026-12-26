import hashlib
import hmac
import time

import requests
from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import text

from .config import PROVIDER_SECRET, PROVIDER_URL
from .db import engine
from .schemas import PaymentEvent

router = APIRouter(prefix="/payments")


def start_payment(order_id: int, amount: int) -> str:
    """Ask the provider to charge the customer and return the payment id."""
    for attempt in range(5):
        try:
            response = requests.post(
                f"{PROVIDER_URL}/charges", json={"order_id": order_id, "amount": amount}, timeout=3
            )
            response.raise_for_status()
            return response.json()["id"]
        except requests.RequestException:
            time.sleep(1)
    raise HTTPException(502, "The payment provider does not answer")


@router.post("/webhook")
async def webhook(request: Request, x_signature: str = Header()):
    body = await request.body()
    expected = hmac.new(PROVIDER_SECRET.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, x_signature):
        raise HTTPException(401)
    event = PaymentEvent.model_validate_json(body)
    with engine.begin() as db:
        db.execute(
            text("UPDATE orders SET status = :status WHERE id = :id"),
            {"status": event.status, "id": event.order_id},
        )
        if event.status == "paid":
            db.execute(
                text("UPDATE loyalty SET points = points + 10 WHERE user_id ="
                     " (SELECT user_id FROM orders WHERE id = :id)"),
                {"id": event.order_id},
            )
    return {"ok": True}
