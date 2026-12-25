"""VLAN routes. Any logged in user can read them, only the admin can change them."""
import ipaddress

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_admin
from ..models import Vlan
from ..responses import ApiError, ok
from ..schemas import VlanIn, VlanPatch
from ..serializers import vlan_out

router = APIRouter(prefix="/vlans", tags=["vlans"])


def _get(db: Session, vlan_id: int) -> Vlan:
    vlan = db.get(Vlan, vlan_id)
    if vlan is None:
        raise ApiError(404, f"VLAN {vlan_id} not found")
    return vlan


@router.get("")
def list_vlans(_=Depends(get_current_user), db: Session = Depends(get_db)):
    return ok([vlan_out(v) for v in db.scalars(select(Vlan).order_by(Vlan.vlan_id))])


@router.get("/{vlan_id}")
def get_vlan(vlan_id: int, _=Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(vlan_out(_get(db, vlan_id)))


@router.post("", status_code=201)
def create_vlan(body: VlanIn, _=Depends(require_admin), db: Session = Depends(get_db)):
    if db.get(Vlan, body.vlan_id):
        raise ApiError(400, f"VLAN {body.vlan_id} already exists", "CONFLICT")
    new_net = ipaddress.IPv4Network(body.subnet)
    for other in db.scalars(select(Vlan)):
        if new_net.overlaps(ipaddress.IPv4Network(other.subnet)):
            raise ApiError(400, f"Subnet overlaps VLAN {other.vlan_id} ({other.subnet})", "CONFLICT")
    vlan = Vlan(**body.model_dump())
    db.add(vlan)
    db.commit()
    return ok(vlan_out(vlan), 201)


@router.patch("/{vlan_id}")
def update_vlan(vlan_id: int, body: VlanPatch, _=Depends(require_admin), db: Session = Depends(get_db)):
    vlan = _get(db, vlan_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(vlan, field, value)
    db.commit()
    return ok(vlan_out(vlan))


@router.delete("/{vlan_id}")
def delete_vlan(vlan_id: int, _=Depends(require_admin), db: Session = Depends(get_db)):
    vlan = _get(db, vlan_id)
    db.delete(vlan)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(400, "VLAN is still used by a switch port", "CONFLICT")
    return ok({"message": f"VLAN {vlan_id} deleted"})
