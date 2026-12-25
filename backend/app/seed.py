"""Fills the database with starting data: the tables, the first admin from .env, 4 VLANs and 8 ports.

Run from the backend folder:
    python -m app.seed

It is safe to run again, it skips anything that already exists.
"""
from sqlalchemy import select

from .config import ADMIN_EMAIL, ADMIN_NAME, ADMIN_PASSWORD
from .database import Base, SessionLocal, engine
from .models import SwitchPort, User, Vlan
from .security import hash_password

VLANS = [
    # id, name, subnet, gateway, inter-VLAN routing
    (10, "Finance", "10.10.10.0/24", "10.10.10.1", True),
    (20, "Engineering", "10.10.20.0/24", "10.10.20.1", True),
    (30, "Guest", "10.10.30.0/24", "10.10.30.1", False),   # isolated: routing off
    (99, "Management", "10.10.99.0/24", "10.10.99.1", True),
]

PORTS = [
    # number, name, mode, access vlan, trunk vlans
    (1, "Gi0/1 Finance desk", "ACCESS", 10, []),
    (2, "Gi0/2 Engineering lab", "ACCESS", 20, []),
    (3, "Gi0/3 Guest Wi-Fi", "ACCESS", 30, []),
    (4, "Gi0/4 Uplink trunk", "TRUNK", None, [10, 20]),
    (5, "Gi0/5 Finance spare", "ACCESS", 10, []),
    (6, "Gi0/6 Engineering spare", "ACCESS", 20, []),
    (7, "Gi0/7 Server trunk", "TRUNK", None, [10, 20, 99]),
    (8, "Gi0/8 Management", "ACCESS", 99, []),
]


def main() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == ADMIN_EMAIL.lower()))
        if admin is None:
            if len(ADMIN_PASSWORD) < 8 or ADMIN_PASSWORD.startswith("CHANGE_ME"):
                raise SystemExit("Set a real ADMIN_PASSWORD (8+ chars) in .env first")
            admin = User(name=ADMIN_NAME, email=ADMIN_EMAIL.lower(),
                         password_hash=hash_password(ADMIN_PASSWORD), role="admin")
            db.add(admin)
            db.flush()
            print(f"created admin {admin.email}")

        for vid, name, subnet, gw, routing in VLANS:
            if db.get(Vlan, vid) is None:
                db.add(Vlan(vlan_id=vid, name=name, subnet=subnet, gateway_ip=gw, routing_enabled=routing))
                print(f"created VLAN {vid} {name}")
        db.flush()

        for number, name, mode, access_vlan, trunk in PORTS:
            if db.scalar(select(SwitchPort).where(SwitchPort.port_number == number)) is None:
                port = SwitchPort(port_number=number, name=name, mode=mode,
                                  access_vlan_id=access_vlan, owner_id=admin.id)
                port.allowed_vlans = [db.get(Vlan, v) for v in trunk]
                db.add(port)
                print(f"created port {number} ({mode})")
        db.commit()
    print("seed done - every port starts owned by the admin; reassign with PATCH /api/v1/ports/{id}")


if __name__ == "__main__":
    main()
