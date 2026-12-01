"""Explicit initialization. Prompts for demo passwords without echoing."""
from getpass import getpass
from decimal import Decimal
from app.auth import passwords
from app.core import Settings
from app.database import Base, Order, User, database

def main():
    engine, sessions = database(Settings.from_env().database_url)
    credentials = {}
    for name in ("user_a", "user_b"):
        password = getpass(f"Set password for {name} (at least 12 characters): ")
        if len(password) < 12:
            raise ValueError("Password must have at least 12 characters")
        credentials[name] = passwords.hash(password)
    Base.metadata.create_all(engine)
    with sessions.begin() as db:
        for name, hashed in credentials.items():
            if db.get(User, name) is None:
                db.add(User(id=name, password_hash=hashed))
        db.flush()
        for order_id, owner in (("ORD001", "user_a"), ("ORD002", "user_b")):
            if db.get(Order, order_id) is None:
                db.add(Order(id=order_id, owner_id=owner, status="shipped",
                             items=[{"name": "演示商品", "quantity": 1}], total_amount=Decimal("299.00")))
    print("Initialized demo users and orders. Existing passwords preserved.")

if __name__ == "__main__":
    main()
