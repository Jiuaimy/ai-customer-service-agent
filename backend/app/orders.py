from .core import fail
from .database import Order


class OrderRepository:
    def __init__(self, db):
        self.db = db

    def find(self, order_id):
        return self.db.get(Order, order_id)


class OrderService:
    def __init__(self, repository, principal):
        self.repository = repository
        self.principal = principal

    def get_order(self, order_id):
        order = self.repository.find(order_id)
        if order is None:
            fail(404, "ORD_NOT_FOUND")
        if order.owner_id != self.principal.user_id:
            fail(403, "ORD_NOT_ACCESSIBLE")
        # Explicit allowlist excludes owner identity, address and contact details.
        return {
            "success": True, "order_id": order.id, "status": order.status,
            "items": [{"name": item["name"], "quantity": item["quantity"]} for item in order.items], "total_amount": str(order.total_amount),
            "created_at": order.created_at.isoformat(),
        }
