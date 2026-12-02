from .core import fail
from .database import Order


class OrderRepository:
    def __init__(self, db):
        self.db = db

    def find(self, order_id):
        return self.db.get(Order, order_id)


class OrderService:
    def __init__(self, sessions, principal):
        self.sessions = sessions
        self.principal = principal

    def get_order(self, order_id):
        # The Tool's execution thread owns the Session from creation to close.
        with self.sessions() as db:
            order = OrderRepository(db).find(order_id)
            if order is None:
                fail(404, "ORD_NOT_FOUND")
            if order.owner_id != self.principal.user_id:
                fail(403, "ORD_NOT_ACCESSIBLE")
            # Materialize only public fields while the Session is still open.
            return {
                "success": True, "order_id": order.id, "status": order.status,
                "items": [{"name": item["name"], "quantity": item["quantity"]} for item in order.items],
                "total_amount": str(order.total_amount),
                "created_at": order.created_at.isoformat(),
            }
