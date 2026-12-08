"""Authentication endpoints: credential exchange, registration, and current-principal lookup."""

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Claims
from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
    verify_supabase_access_token,
)
from app.db.session import get_db_session
from app.models.identity import Business, Permission, Role, User, role_permissions, user_roles
from app.services.supabase_identity import link_supabase_identity as link_identity
from app.schemas.auth import (
    AuthenticatedUser,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


class SupabaseLinkRequest(BaseModel):
    access_token: str = Field(min_length=32, max_length=8192)


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
) -> LoginResponse:
    result = await session.execute(
        select(User)
        .join(Business, Business.id == User.business_id)
        .where(
            Business.code == payload.business_code.strip(),
            Business.active.is_(True),
            User.email == payload.email.lower(),
            User.active.is_(True),
        )
    )
    user = result.scalar_one_or_none()
    # One generic error for both unknown-user and bad-password paths so the
    # endpoint never becomes a tenant/user enumeration oracle.
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    return LoginResponse(
        access_token=create_access_token(user.id, user.business_id, user.branch_id),
        user=AuthenticatedUser(
            id=str(user.id),
            email=user.email,
            display_name=user.display_name,
            business_id=str(user.business_id),
            branch_id=str(user.branch_id) if user.branch_id else None,
        ),
    )


@router.get("/me")
async def me(claims: Claims) -> dict:
    """Return the verified JWT claims for the current principal."""
    return claims


@router.post("/supabase/link")
async def link_supabase_identity(
    payload: SupabaseLinkRequest,
    claims: Claims,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    """Link a verified Supabase subject to the currently authenticated ERP user."""
    if claims.get("auth_provider") == "supabase":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sign in with existing ERP03 credentials before linking Supabase",
        )
    try:
        erp_user_id = UUID(claims["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid ERP identity"
        ) from exc

    erp_user = await session.scalar(
        select(User)
        .join(Business, Business.id == User.business_id)
        .where(
            User.id == erp_user_id,
            User.active.is_(True),
            Business.active.is_(True),
        )
    )
    if erp_user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="ERP user is inactive")

    identity = await verify_supabase_access_token(payload.access_token)
    try:
        supabase_user_id = UUID(identity["id"])
        supabase_email = identity["email"]
        if not isinstance(supabase_email, str):
            raise TypeError("Supabase email must be a string")
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Supabase identity"
        ) from exc

    await link_identity(session, erp_user, supabase_user_id, supabase_email)
    return {"status": "linked", "user_id": str(erp_user.id)}


@router.post("/register", response_model=RegisterResponse)
async def register(
    payload: RegisterRequest,
    session: AsyncSession = Depends(get_db_session),
) -> RegisterResponse:
    """Register a new business and admin user.

    Creates a business, an owner user, assigns the Owner role with default
    permissions, and returns a JWT access token. This is a self-service
    onboarding endpoint — no prior authentication required.
    """
    # Check if business already exists
    existing_business = await session.scalar(
        select(Business).where(Business.code == payload.business_code.strip())
    )
    if existing_business:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Business code already exists",
        )

    # Check if user email already exists
    existing_user = await session.scalar(select(User).where(User.email == payload.email.lower()))
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )

    async with session.begin():
        # Create business
        business = Business(
            id=uuid4(),
            name=payload.business_name or payload.business_code,
            code=payload.business_code.strip(),
            default_currency=payload.default_currency or "MMK",
            timezone=payload.timezone or "Asia/Yangon",
            locale=payload.locale or "my-MM",
            active=True,
        )
        session.add(business)
        await session.flush()

        # Create owner user
        user = User(
            id=uuid4(),
            business_id=business.id,
            email=payload.email.lower(),
            password_hash=hash_password(payload.password),
            display_name=payload.display_name,
            active=True,
        )
        session.add(user)
        await session.flush()

        # Ensure permissions exist
        perm_codes = {
            "sales.create",
            "products.manage",
            "customers.manage",
            "suppliers.manage",
            "purchases.receive",
        }
        permissions = (
            await session.scalars(select(Permission).where(Permission.code.in_(perm_codes)))
        ).all()
        perm_by_code = {p.code: p for p in permissions}

        missing = [c for c in perm_codes if c not in perm_by_code]
        if missing:
            for code in missing:
                session.add(Permission(id=uuid4(), code=code, description=f"{code} permission"))
            await session.flush()
            permissions = (
                await session.scalars(select(Permission).where(Permission.code.in_(perm_codes)))
            ).all()
            perm_by_code = {p.code: p for p in permissions}

        # Create Owner role
        owner_role = Role(
            id=uuid4(),
            business_id=business.id,
            name="Owner",
        )
        session.add(owner_role)
        await session.flush()

        # Assign permissions to Owner role
        for code in perm_codes:
            await session.execute(
                role_permissions.insert().values(
                    role_id=owner_role.id,
                    permission_id=perm_by_code[code].id,
                )
            )

        # Assign Owner role to user
        await session.execute(
            user_roles.insert().values(
                user_id=user.id,
                role_id=owner_role.id,
            )
        )

    return RegisterResponse(
        business_id=str(business.id),
        user_id=str(user.id),
        message="Registration successful",
    )
