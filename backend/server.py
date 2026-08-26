from datetime import datetime, timedelta, timezone
import hashlib
import logging
import os
import secrets
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

import bcrypt
import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI, Header, HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, EmailStr, Field
from starlette.middleware.cors import CORSMiddleware

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")
client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = client[os.environ["DB_NAME"]]
app = FastAPI(title="BodyForge API")
api = APIRouter(prefix="/api")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bodyforge")


class EmailAuth(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    name: Optional[str] = None


class ForgotPassword(BaseModel):
    email: EmailStr


class OAuthSession(BaseModel):
    session_id: str


class ProfileUpdate(BaseModel):
    name: str
    age: int = Field(ge=13, le=100)
    height: str
    weight: str
    country: str
    goal: str
    experience: str
    diet: str


def public_user(user: Dict[str, Any]) -> Dict[str, Any]:
    return {k: user.get(k) for k in (
        "user_id", "email", "name", "picture", "age", "height", "weight",
        "country", "goal", "experience", "diet", "onboarding_complete"
    ) if k in user}


async def issue_session(user: Dict[str, Any]) -> Dict[str, Any]:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    await db.user_sessions.insert_one({
        "session_token": token, "user_id": user["user_id"], "created_at": now,
        "expires_at": now + timedelta(days=7),
    })
    return {"session_token": token, "user": public_user(user)}


async def current_user(authorization: Optional[str]) -> Dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentication required")
    token = authorization[7:]
    session = await db.user_sessions.find_one({"session_token": token}, {"_id": 0})
    if not session:
        raise HTTPException(401, "Session expired")
    expires = session["expires_at"]
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(401, "Session expired")
    user = await db.users.find_one({"user_id": session["user_id"]}, {"_id": 0})
    if not user:
        raise HTTPException(401, "User not found")
    return user


@app.on_event("startup")
async def create_indexes() -> None:
    await db.users.create_index("email", unique=True)
    await db.users.create_index("user_id", unique=True)
    await db.user_sessions.create_index("session_token", unique=True)
    await db.user_sessions.create_index("expires_at", expireAfterSeconds=0)


@api.get("/")
async def root() -> Dict[str, str]:
    return {"message": "BodyForge API ready"}


@api.post("/auth/register")
async def register(payload: EmailAuth) -> Dict[str, Any]:
    email = payload.email.lower()
    if await db.users.find_one({"email": email}, {"_id": 0}):
        raise HTTPException(409, "An account with this email already exists")
    user = {"user_id": f"user_{uuid.uuid4().hex[:12]}", "email": email,
            "name": payload.name or email.split("@")[0].title(),
            "password_hash": bcrypt.hashpw(payload.password.encode(), bcrypt.gensalt()).decode(),
            "onboarding_complete": False, "created_at": datetime.now(timezone.utc)}
    await db.users.insert_one(user)
    return await issue_session(user)


@api.post("/auth/login")
async def login(payload: EmailAuth) -> Dict[str, Any]:
    user = await db.users.find_one({"email": payload.email.lower()}, {"_id": 0})
    if not user or not user.get("password_hash") or not bcrypt.checkpw(payload.password.encode(), user["password_hash"].encode()):
        raise HTTPException(401, "Invalid email or password")
    return await issue_session(user)


@api.post("/auth/forgot-password")
async def forgot_password(payload: ForgotPassword) -> Dict[str, str]:
    exists = await db.users.find_one({"email": payload.email.lower()}, {"_id": 0})
    # Do not reveal whether an account exists; email delivery can be added later.
    return {"message": "If an account exists, reset instructions will be sent shortly." if exists else "If an account exists, reset instructions will be sent shortly."}


@api.post("/auth/session")
async def oauth_session(payload: OAuthSession) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=15) as http:
        response = await http.get("https://demobackend.emergentagent.com/auth/v1/env/oauth/session-data", headers={"X-Session-ID": payload.session_id})
    if response.status_code != 200:
        raise HTTPException(401, "Invalid or expired Google session")
    data = response.json()
    email = data.get("email", "").lower()
    if not email:
        raise HTTPException(401, "Google account email unavailable")
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if not user:
        user = {"user_id": f"user_{uuid.uuid4().hex[:12]}", "email": email, "name": data.get("name") or email.split("@")[0].title(), "picture": data.get("picture"), "onboarding_complete": False, "created_at": datetime.now(timezone.utc)}
        await db.users.insert_one(user)
    return await issue_session(user)


@api.get("/auth/me")
async def me(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    return {"user": public_user(await current_user(authorization))}


@api.put("/profile")
async def update_profile(payload: ProfileUpdate, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    values = payload.model_dump()
    values["onboarding_complete"] = True
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": values})
    updated = await db.users.find_one({"user_id": user["user_id"]}, {"_id": 0})
    return {"user": public_user(updated)}


@api.get("/dashboard")
async def dashboard(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    return {"user": public_user(user), "streak": 0, "weekly_goal": 3, "completed_workouts": 0}


app.include_router(api)
app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("shutdown")
async def shutdown_db_client() -> None:
    client.close()