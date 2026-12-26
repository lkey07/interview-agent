from pydantic import BaseModel


class OrderIn(BaseModel):
    product_id: int
    quantity: int


class OrderOut(BaseModel):
    id: int
    status: str


class TransferIn(BaseModel):
    to_user: int
    amount: int


class PaymentEvent(BaseModel):
    event_id: str
    order_id: int
    status: str
