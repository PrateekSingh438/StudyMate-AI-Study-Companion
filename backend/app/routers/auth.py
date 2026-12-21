"""Account and session management."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from pydantic.networks import validate_email
from sqlalchemy.orm import Session
from ..ratelimit import limiter
from ..database import get_db
from ..models import User, KnowledgeBase
from ..schemas import UserCreate, UserOut, Token, ProfileUpdate, ChangePassword
from ..auth import hash_password, verify_password, create_access_token, get_current_user
from ..services.purge import purge_course, purge_account
from ..services.provider_keys import forget
from .google import router as google_router

router = APIRouter(prefix="/auth", tags=["auth"])

router.include_router(google_router)


@router.post("/register", response_model=Token)
@limiter.limit("10/hour")
def register(request: Request, body: UserCreate, db: Session = Depends(get_db)):
    if db.query(User).filter_by(email=body.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(email=body.email, hashed_password=hash_password(body.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return Token(access_token=create_access_token(user))


@router.post("/login", response_model=Token)
@limiter.limit("20/minute")
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(),
          db: Session = Depends(get_db)):
    # OAuth2 form uses "username" for the email field. Normalize it the way
    # registration's EmailStr does (lowercase domain), or mixed-case domains can't sign in.
    try:
        email = validate_email(form.username)[1]
    except ValueError:
        email = form.username
    user = db.query(User).filter_by(email=email).first()
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return Token(access_token=create_access_token(user))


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
    return logout(db, user)


@router.post("/logout")
def logout(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    user.session_version = User.session_version + 1
    db.commit()
    return {"ok": True}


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
