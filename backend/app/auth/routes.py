"""
Authentication routes — login and register.
"""

import hashlib
from datetime import datetime

import structlog
import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.jwt import create_access_token
from app.config import get_settings
from app.database import get_collection, COLLECTIONS
from app.models.user import UserCreate, UserLogin, TokenResponse, UserResponse
from app.auth.dependencies import get_current_user

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])

# Password hashing helpers
def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    try:
        return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))
    except Exception:
        return False


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(user_data: UserCreate):
    """Register a new user.

    Args:
        user_data: Username, password, and optional email.

    Returns:
        Created user details (no password).
    """
    users = get_collection(COLLECTIONS["users"])

    # Check if username already exists
    existing = await users.find_one({"username": user_data.username})
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        )

    # Create user document
    now = datetime.utcnow()
    user_doc = {
        "username": user_data.username,
        "email": user_data.email,
        "hashed_password": hash_password(user_data.password),
        "is_active": True,
        "role": "user",
        "created_at": now,
        "updated_at": now,
    }

    result = await users.insert_one(user_doc)
    logger.info("User registered", username=user_data.username, id=str(result.inserted_id))

    # Log audit event
    audit = get_collection(COLLECTIONS["audit_logs"])
    await audit.insert_one({
        "action": "register",
        "user_id": str(result.inserted_id),
        "resource_type": "user",
        "resource_id": str(result.inserted_id),
        "details": f"User {user_data.username} registered",
        "request_hash": hashlib.sha256(user_data.username.encode()).hexdigest(),
        "response_hash": "",
        "ip_address": "",
        "metadata": {},
        "created_at": now,
    })

    return UserResponse(
        username=user_doc["username"],
        email=user_doc["email"],
        role=user_doc["role"],
        is_active=user_doc["is_active"],
        created_at=user_doc["created_at"],
    )


@router.post("/login", response_model=TokenResponse)
async def login(login_data: UserLogin):
    """Authenticate user and return JWT token.

    Args:
        login_data: Username and password.

    Returns:
        JWT access token.
    """
    users = get_collection(COLLECTIONS["users"])

    # Find user
    user = await users.find_one({"username": login_data.username})
    if not user or not verify_password(login_data.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    if not user.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled",
        )

    # Create JWT token
    settings = get_settings()
    access_token = create_access_token(data={"sub": user["username"]})

    logger.info("User logged in", username=login_data.username)

    # Log audit event
    audit = get_collection(COLLECTIONS["audit_logs"])
    await audit.insert_one({
        "action": "login",
        "user_id": str(user["_id"]),
        "resource_type": "user",
        "resource_id": str(user["_id"]),
        "details": f"User {login_data.username} logged in",
        "request_hash": hashlib.sha256(login_data.username.encode()).hexdigest(),
        "response_hash": "",
        "ip_address": "",
        "metadata": {},
        "created_at": datetime.utcnow(),
    })

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.jwt_access_token_expire_minutes * 60,
    )

@router.get("/me", response_model=UserResponse)
async def get_me(current_user: dict = Depends(get_current_user)):
    """Get current authenticated user profile."""
    return UserResponse(
        username=current_user.get("username"),
        email=current_user.get("email"),
        role=current_user.get("role", "user"),
        is_active=current_user.get("is_active", True),
        created_at=current_user.get("created_at", datetime.utcnow())
    )
