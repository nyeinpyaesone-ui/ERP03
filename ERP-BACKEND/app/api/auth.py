"""Authentication endpoints: credential exchange, registration, and current-principal lookup."""

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import Claims
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db_session
from app.models.identity import Business, Permission, Role, User, role_permissions, user_roles
from app.schemas.auth import (
    AuthenticatedUser,
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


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


@router.post("/register", response_model=RegisterResponse)
async def register(
    payload: RegisterRequest,
    session: AsyncSession = Depends(get_db_session),
) -> RegisterResponse:
    """Register a business and its owner in one atomic transaction."""
    async with session.begin():
        existing_business = await session.scalar(
            select(Business).where(Business.code == payload.business_code.strip())
        )
        if existing_business:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Business code already exists",
            )

        existing_user = await session.scalar(
            select(User).where(User.email == payload.email.lower())
        )
        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already registered",
            )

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
        perm_by_code = {permission.code: permission for permission in permissions}

        missing = perm_codes - perm_by_code.keys()
        if missing:
            for code in sorted(missing):
                session.add(Permission(id=uuid4(), code=code, description=f"{code} permission"))
            await session.flush()
            permissions = (
                await session.scalars(select(Permission).where(Permission.code.in_(perm_codes)))
            ).all()
            perm_by_code = {permission.code: permission for permission in permissions}

        owner_role = Role(id=uuid4(), business_id=business.id, name="Owner")
        session.add(owner_role)
        await session.flush()

        for code in sorted(perm_codes):
            await session.execute(
                role_permissions.insert().values(
                    role_id=owner_role.id,
                    permission_id=perm_by_code[code].id,
                )
            )

        await session.execute(
            user_roles.insert().values(user_id=user.id, role_id=owner_role.id)
        )

        business_id = str(business.id)
        user_id = str(user.id)

    return RegisterResponse(
        business_id=business_id,
        user_id=user_id,
        message="Registration successful",
    )
