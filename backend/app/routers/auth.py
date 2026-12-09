"""Register / login / logout / me / change password. JWT lives in an HttpOnly cookie, never localStorage."""
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import COOKIE_NAME, COOKIE_SECURE, JWT_EXPIRE_MINUTES
from ..database import get_db
from ..deps import get_current_user
from ..models import User
from ..responses import ApiError, ok
from ..schemas import ChangePasswordIn, LoginIn, ProfileUpdateIn, RegisterIn
from ..security import create_access_token, encrypt, hash_password, verify_password
from ..serializers import user_out

router = APIRouter(prefix="/auth", tags=["auth"])

# A real hash of a random string, so a login for an unknown email takes as long as a wrong password.
_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password-1")


def _set_auth_cookie(response: JSONResponse, user: User) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_access_token(user.id, user.role, user.token_version),
        httponly=True,              # JavaScript cannot read it (XSS cannot steal it)
        secure=COOKIE_SECURE,       # false in Phases 1-2 (HTTP), true in Phase 3 (HTTPS)
        samesite="strict",          # not sent on cross-site requests (CSRF)
        max_age=JWT_EXPIRE_MINUTES * 60,
        path="/",
    )


@router.post("/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    user = User(
        name=body.name,
        email=body.email,
        password_hash=hash_password(body.password),
        phone_encrypted=encrypt(body.phone),
        role="user",                # nobody can register themselves as admin
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(400, "An account with this email already exists", "EMAIL_TAKEN")
    return ok(user_out(user), 201)


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email))
    password_ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not password_ok:
        raise ApiError(401, "Invalid email or password", "INVALID_CREDENTIALS")
    response = ok({"user": user_out(user), "expires_in_minutes": JWT_EXPIRE_MINUTES})
    _set_auth_cookie(response, user)
    return response


@router.post("/logout")
def logout():
    response = ok({"message": "Logged out"})
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=COOKIE_SECURE, samesite="strict")
    return response


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return ok(user_out(user))


@router.patch("/me")
def update_profile(body: ProfileUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.name is not None:
        user.name = body.name
    if "phone" in body.model_fields_set:
        user.phone_encrypted = encrypt(body.phone)
    db.commit()
    return ok(user_out(user))


@router.put("/password")
def change_password(body: ChangePasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise ApiError(400, "Current password is incorrect", "WRONG_PASSWORD")
    if body.current_password == body.new_password:
        raise ApiError(400, "New password must be different", "SAME_PASSWORD")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1        # every previously issued JWT is now rejected
    db.commit()
    response = ok({"message": "Password changed; other sessions were logged out"})
    _set_auth_cookie(response, user)   # keep THIS session alive with a fresh token
    return response
