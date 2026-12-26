from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from .config import PAGE_SIZE
from .db import engine
from .schemas import OrderIn, OrderOut

router = APIRouter(prefix="/orders")


@router.post("", response_model=OrderOut)
def create_order(order: OrderIn, user_id: int):
    with engine.connect() as db:
        stock = db.execute(
            text("SELECT stock FROM products WHERE id = :id"), {"id": order.product_id}
        ).scalar()
        if stock is None:
            raise HTTPException(404, "No such product")
        if stock < order.quantity:
            raise HTTPException(409, "Sold out")
        db.execute(
            text("UPDATE products SET stock = :left WHERE id = :id"),
            {"left": stock - order.quantity, "id": order.product_id},
        )
        db.commit()
        order_id = db.execute(
            text(
                "INSERT INTO orders (user_id, product_id, quantity, status)"
                " VALUES (:user_id, :product_id, :quantity, 'new') RETURNING id"
            ),
            {"user_id": user_id, **order.model_dump()},
        ).scalar()
        db.commit()
    return OrderOut(id=order_id, status="new")


@router.get("")
def list_orders(user_id: int, page: int = 0):
    with engine.connect() as db:
        orders = db.execute(
            text(
                "SELECT id, product_id, quantity, status FROM orders"
                " WHERE user_id = :user_id ORDER BY created_at DESC LIMIT :limit OFFSET :offset"
            ),
            {"user_id": user_id, "limit": PAGE_SIZE, "offset": page * PAGE_SIZE},
        ).mappings().all()
        result = []
        for order in orders:
            product = db.execute(
                text("SELECT name, price FROM products WHERE id = :id"), {"id": order["product_id"]}
            ).mappings().one()
            result.append({**order, "product": dict(product)})
    return result
