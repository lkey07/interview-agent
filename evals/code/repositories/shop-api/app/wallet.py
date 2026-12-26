from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from .db import locked_wallets
from .schemas import TransferIn

router = APIRouter(prefix="/wallet")


@router.post("/transfer")
def transfer(order: TransferIn, user_id: int):
    with locked_wallets(user_id, order.to_user) as (db, balances):
        if balances[user_id] < order.amount:
            raise HTTPException(409, "Not enough money")
        for owner, change in ((user_id, -order.amount), (order.to_user, order.amount)):
            db.execute(
                text("UPDATE wallets SET balance = :balance WHERE user_id = :id"),
                {"balance": balances[owner] + change, "id": owner},
            )
    return {"balance": balances[user_id] - order.amount}
