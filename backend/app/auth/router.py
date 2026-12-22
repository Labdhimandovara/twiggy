"""FastAPI routers for authentication, user profiles, addresses, and /api/eval/token."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.constants import CITY_CENTRE_COORDS, normalize_allergens
from app.auth.rate_limit import enforce_eval_rate_limit
from app.auth.schemas import (
    AddressCreateRequest,
    AddressOut,
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UserProfileOut,
)
from app.auth.security import (
    AUTH_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    create_access_token,
    generate_csrf_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.commerce.repository import invalidate_unconsumed_confirmations
from app.config import settings
from app.database.models import Address, User, UserProfile
from app.database.session import get_db

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
profile_router = APIRouter(prefix="/api/profile", tags=["profile"])
eval_router = APIRouter(prefix="/api/eval", tags=["evaluation"])


def _set_auth_cookie(response: Response, token: str, max_age_seconds: int) -> None:
    is_prod = settings.app_env == "production"
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=max_age_seconds,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=generate_csrf_token(),
        httponly=False,
        samesite="lax",
        secure=is_prod,
        max_age=max_age_seconds,
        path="/",
    )


def _build_profile_out(user: User, db: Session) -> UserProfileOut:
    profile = db.get(UserProfile, user.id)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User profile not found.")
    addresses = list(
        db.scalars(
            select(Address).where(Address.user_id == user.id).order_by(Address.created_at.asc())
        ).all()
    )
    return UserProfileOut(
        user_id=user.id,
        email=user.email,
        is_eval_user=user.is_eval_user,
        name=profile.name,
        city=profile.city,
        lat=profile.lat,
        lng=profile.lng,
        diet=profile.diet,
        allergens=list(profile.allergens or []),
        unsupported_allergens=list(profile.unsupported_allergens or []),
        has_unsupported_allergens=bool(profile.unsupported_allergens),
        default_budget=profile.default_budget,
        addresses=[AddressOut.model_validate(a) for a in addresses],
    )


@auth_router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, response: Response, db: Session = Depends(get_db)) -> AuthResponse:
    """Register a new user with Argon2 password hashing and initial profile."""
    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    canonical_allergens, unsupported_allergens = normalize_allergens(payload.allergens)
    default_lat, default_lng = CITY_CENTRE_COORDS[payload.city]
    lat = payload.lat if payload.lat is not None else default_lat
    lng = payload.lng if payload.lng is not None else default_lng

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        is_eval_user=False,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        name=payload.name.strip(),
        city=payload.city,
        lat=lat,
        lng=lng,
        diet=payload.diet,
        allergens=canonical_allergens,
        unsupported_allergens=unsupported_allergens,
        default_budget=payload.default_budget,
    )
    db.add(profile)

    if payload.address_line:
        db.add(
            Address(
                user_id=user.id,
                label="Home",
                address_line=payload.address_line.strip(),
                city=payload.city,
                lat=lat,
                lng=lng,
                is_default=True,
            )
        )

    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, is_eval_user=False)
    _set_auth_cookie(response, token, settings.jwt_access_token_expire_minutes * 60)

    return AuthResponse(access_token=token, user=_build_profile_out(user, db))


@auth_router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> AuthResponse:
    """Authenticate an existing user and issue an expiring JWT + HttpOnly cookie."""
    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(user.id, is_eval_user=user.is_eval_user)
    _set_auth_cookie(response, token, settings.jwt_access_token_expire_minutes * 60)

    return AuthResponse(access_token=token, user=_build_profile_out(user, db))


@auth_router.post("/logout")
def logout(response: Response) -> dict[str, str]:
    """Clear the HttpOnly authentication and CSRF cookies."""
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@auth_router.get("/me", response_model=UserProfileOut)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> UserProfileOut:
    """Return the authenticated user's profile without exposing credentials."""
    return _build_profile_out(current_user, db)


@profile_router.get("", response_model=UserProfileOut)
def get_profile(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> UserProfileOut:
    """Return the authenticated user's dietary, allergen, and location profile."""
    return _build_profile_out(current_user, db)


@profile_router.put("", response_model=UserProfileOut)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileOut:
    """Update the authenticated user's own profile."""
    profile = db.get(UserProfile, current_user.id)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User profile not found.")

    if payload.name is not None:
        profile.name = payload.name.strip()
    if payload.city is not None:
        profile.city = payload.city
        if payload.lat is None and payload.lng is None:
            profile.lat, profile.lng = CITY_CENTRE_COORDS[payload.city]
    if payload.lat is not None:
        profile.lat = payload.lat
    if payload.lng is not None:
        profile.lng = payload.lng
    if payload.diet is not None:
        profile.diet = payload.diet
    if payload.allergens is not None:
        canonical, unsupported = normalize_allergens(payload.allergens)
        profile.allergens = canonical
        profile.unsupported_allergens = unsupported
    if payload.default_budget is not None:
        profile.default_budget = payload.default_budget

    invalidate_unconsumed_confirmations(db, current_user.id, reason="profile_modified")
    db.commit()
    return _build_profile_out(current_user, db)


@profile_router.get("/addresses", response_model=list[AddressOut])
def list_addresses(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[AddressOut]:
    """List saved delivery addresses belonging strictly to the authenticated user."""
    rows = db.scalars(
        select(Address).where(Address.user_id == current_user.id).order_by(Address.created_at.asc())
    ).all()
    return [AddressOut.model_validate(r) for r in rows]


@profile_router.post("/addresses", response_model=AddressOut, status_code=status.HTTP_201_CREATED)
def create_address(
    payload: AddressCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AddressOut:
    """Create a delivery address for the authenticated user."""
    if payload.is_default:
        db.execute(update(Address).where(Address.user_id == current_user.id).values(is_default=False))

    default_lat, default_lng = CITY_CENTRE_COORDS[payload.city]
    addr = Address(
        user_id=current_user.id,
        label=payload.label.strip(),
        address_line=payload.address_line.strip(),
        city=payload.city,
        lat=payload.lat if payload.lat is not None else default_lat,
        lng=payload.lng if payload.lng is not None else default_lng,
        is_default=payload.is_default,
    )
    db.add(addr)
    invalidate_unconsumed_confirmations(db, current_user.id, reason="address_modified")
    db.commit()
    db.refresh(addr)
    return AddressOut.model_validate(addr)


@eval_router.post(
    "/token",
    response_model=EvalTokenResponse,
    dependencies=[Depends(enforce_eval_rate_limit)],
)
def issue_eval_token(payload: EvalTokenRequest, db: Session = Depends(get_db)) -> EvalTokenResponse:
    """Create a fresh isolated evaluation user and return a scoped Bearer token."""
    canonical_allergens, unsupported_allergens = normalize_allergens(payload.allergens)
    lat, lng = CITY_CENTRE_COORDS[payload.city]

    eval_user = User(
        id=uuid.uuid4(),
        email=None,
        password_hash=None,
        is_eval_user=True,
    )
    db.add(eval_user)
    db.flush()

    profile = UserProfile(
        user_id=eval_user.id,
        name=f"Eval User ({payload.city})",
        city=payload.city,
        lat=lat,
        lng=lng,
        diet=payload.diet,
        allergens=canonical_allergens,
        unsupported_allergens=unsupported_allergens,
        default_budget=payload.budget,
    )
    db.add(profile)
    db.commit()

    token = create_access_token(
        eval_user.id,
        is_eval_user=True,
        expires_minutes=settings.eval_token_expire_minutes,
    )
    return EvalTokenResponse(token=token)
