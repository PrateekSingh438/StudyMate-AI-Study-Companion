"""Account and session management."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from pydantic.networks import validate_email
from sqlalchemy.orm import Session
from ..ratelimit import limiter
from ..database import get_db
from ..models import User, KnowledgeBase
from ..schemas import UserCreate, UserOut, Token, ProfileUpdate, ChangePassword
from ..auth import (ACCESS, REFRESH, REFRESH_COOKIE, check_origin, end_session, get_current_user,
                    hash_password, resolve, start_session, verify_password)
from ..services.purge import purge_course, purge_account
from ..services.provider_keys import forget
from .google import router as google_router

router = APIRouter(prefix="/auth", tags=["auth"])

router.include_router(google_router)


@router.post("/register", response_model=Token)
@limiter.limit("10/hour")
def register(request: Request, response: Response, body: UserCreate, db: Session = Depends(get_db)):
    check_origin(request)
    if db.query(User).filter_by(email=body.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(email=body.email, hashed_password=hash_password(body.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return start_session(response, user)


@router.post("/login", response_model=Token)
@limiter.limit("20/minute")
def login(request: Request, response: Response, form: OAuth2PasswordRequestForm = Depends(),
          db: Session = Depends(get_db)):
    # Login sets the refresh cookie, so another site must not be able to sign a
    # visitor into an account of its choosing.
    check_origin(request)
    # OAuth2 form uses "username" for the email field. Normalize it the way
    # registration's EmailStr does (lowercase domain), or mixed-case domains can't sign in.
    try:
        email = validate_email(form.username)[1]
    except ValueError:
        email = form.username
    user = db.query(User).filter_by(email=email).first()
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return start_session(response, user)


@router.post("/refresh", response_model=Token)
@limiter.limit("60/minute")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    """Trade the refresh cookie for a new access token, and renew the cookie."""
    check_origin(request)
    found = resolve(request.cookies.get(REFRESH_COOKIE, ""), REFRESH, db)
    if not found:
        raise HTTPException(status_code=401, detail="No active session")
    return start_session(response, found[0])


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
@router.patch("/profile", response_model=UserOut)
def update_me(body: ProfileUpdate, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    if body.name is not None:
        user.name = body.name.strip() or None
    if body.institution is not None:
        user.institution = body.institution.strip() or None
    if body.picture is not None:
        user.picture = body.picture.strip() or None
    db.commit()
    db.refresh(user)
    return user


@router.post("/change-password")
def change_password(body: ChangePassword, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(400, "Current password is incorrect")
    if len(body.new_password) < 6:
        raise HTTPException(400, "New password must be at least 6 characters")
    user.hashed_password = hash_password(body.new_password)
    return _revoke(db, user)


def _revoke(db: Session, user: User):
    # Bumping the version invalidates every access and refresh token the user holds.
    user.session_version = User.session_version + 1
    db.commit()
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Sign out everywhere. Works from the cookie alone, so an expired access
    token cannot leave a session that the next page load would restore."""
    check_origin(request)
    end_session(response)
    scheme, _, bearer = request.headers.get("authorization", "").partition(" ")
    found = (resolve(bearer, ACCESS, db) if scheme.lower() == "bearer" else None) \
        or resolve(request.cookies.get(REFRESH_COOKIE, ""), REFRESH, db)
    if not found:
        return {"ok": True}
    return _revoke(db, found[0])


@router.delete("/me/data")
def delete_all_data(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Danger zone: wipe all of the user's knowledge bases, documents, conversations,
    quiz history, vectors, uploaded files and saved API keys. The account itself is kept."""
    for kb in db.query(KnowledgeBase).filter_by(owner_id=user.id).order_by(KnowledgeBase.id).with_for_update():
        purge_course(db, kb)
    forget(db, user.id)
    db.commit()
    return {"deleted": True}


@router.delete("/me")
def delete_account(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    active = db.query(User).filter_by(id=user.id, session_version=user.session_version).with_for_update().one()
    purge_account(db, active)
    db.commit()
    return {"deleted": True}
