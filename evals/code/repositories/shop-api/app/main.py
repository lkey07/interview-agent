from fastapi import FastAPI

from . import orders, payments, wallet

app = FastAPI(title="shop-api")
app.include_router(orders.router)
app.include_router(payments.router)
app.include_router(wallet.router)


@app.get("/health")
def health():
    return {"ok": True}
