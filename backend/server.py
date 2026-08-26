from datetime import datetime, timedelta, timezone
import logging
import os
import secrets
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import bcrypt
import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, BackgroundTasks, FastAPI, Header, HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, EmailStr, Field
from starlette.middleware.cors import CORSMiddleware

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

# forge_ai is imported after load_dotenv so EMERGENT_LLM_KEY resolves.
from forge_ai import (  # noqa: E402  pylint: disable=wrong-import-position
    ACTION_SCHEMAS,
    HISTORY_TURN_LIMIT,
    MEMORY_SUMMARY_EVERY,
    ForgeContext,
    generate_reply,
    summarize_memory,
    tier_snapshot,
)

client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = client[os.environ["DB_NAME"]]
app = FastAPI(title="BodyForge API")
api = APIRouter(prefix="/api")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bodyforge")


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------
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


class ChatRequest(BaseModel):
    conversation_id: Optional[str] = None
    message: str = Field(min_length=1, max_length=4000)


class ConversationCreate(BaseModel):
    title: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def public_user(user: Dict[str, Any]) -> Dict[str, Any]:
    return {k: user.get(k) for k in (
        "user_id", "email", "name", "picture", "age", "height", "weight",
        "country", "goal", "experience", "diet", "onboarding_complete",
        "subscription_tier",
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
    # Backfill defaults so downstream code can assume they exist.
    user.setdefault("subscription_tier", "free")
    user.setdefault("ai_memory", {"preferences": [], "goals": [], "takeaways": []})
    return user


def new_user_document(email: str, *, name: str, password_hash: Optional[str] = None,
                      picture: Optional[str] = None) -> Dict[str, Any]:
    return {
        "user_id": f"user_{uuid.uuid4().hex[:12]}",
        "email": email,
        "name": name,
        "picture": picture,
        "password_hash": password_hash,
        "onboarding_complete": False,
        "subscription_tier": "free",
        "ai_memory": {"preferences": [], "goals": [], "takeaways": []},
        "ai_message_count": 0,
        "created_at": datetime.now(timezone.utc),
    }


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------
@app.on_event("startup")
async def create_indexes() -> None:
    await db.users.create_index("email", unique=True)
    await db.users.create_index("user_id", unique=True)
    await db.user_sessions.create_index("session_token", unique=True)
    await db.user_sessions.create_index("expires_at", expireAfterSeconds=0)
    await db.ai_conversations.create_index([("user_id", 1), ("updated_at", -1)])
    await db.ai_messages.create_index([("conversation_id", 1), ("created_at", 1)])


# ---------------------------------------------------------------------------
# Health / Auth
# ---------------------------------------------------------------------------
@api.get("/")
async def root() -> Dict[str, str]:
    return {"message": "BodyForge API ready"}


@api.post("/auth/register")
async def register(payload: EmailAuth) -> Dict[str, Any]:
    email = payload.email.lower()
    if await db.users.find_one({"email": email}, {"_id": 0}):
        raise HTTPException(409, "An account with this email already exists")
    user = new_user_document(
        email,
        name=payload.name or email.split("@")[0].title(),
        password_hash=bcrypt.hashpw(payload.password.encode(), bcrypt.gensalt()).decode(),
    )
    await db.users.insert_one(user)
    return await issue_session(user)


@api.post("/auth/login")
async def login(payload: EmailAuth) -> Dict[str, Any]:
    user = await db.users.find_one({"email": payload.email.lower()}, {"_id": 0})
    if not user or not user.get("password_hash") or not bcrypt.checkpw(
        payload.password.encode(), user["password_hash"].encode()
    ):
        raise HTTPException(401, "Invalid email or password")
    return await issue_session(user)


@api.post("/auth/forgot-password")
async def forgot_password(payload: ForgotPassword) -> Dict[str, str]:
    await db.users.find_one({"email": payload.email.lower()}, {"_id": 0})
    return {"message": "If an account exists, reset instructions will be sent shortly."}


@api.post("/auth/session")
async def oauth_session(payload: OAuthSession) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=15) as http:
        response = await http.get(
            "https://demobackend.emergentagent.com/auth/v1/env/oauth/session-data",
            headers={"X-Session-ID": payload.session_id},
        )
    if response.status_code != 200:
        raise HTTPException(401, "Invalid or expired Google session")
    data = response.json()
    email = data.get("email", "").lower()
    if not email:
        raise HTTPException(401, "Google account email unavailable")
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if not user:
        user = new_user_document(
            email,
            name=data.get("name") or email.split("@")[0].title(),
            picture=data.get("picture"),
        )
        await db.users.insert_one(user)
    return await issue_session(user)


@api.get("/auth/me")
async def me(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    return {"user": public_user(await current_user(authorization))}


@api.put("/profile")
async def update_profile(payload: ProfileUpdate,
                         authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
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


# ---------------------------------------------------------------------------
# Forge AI
# ---------------------------------------------------------------------------
def serialize_conversation(conv: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "conversation_id": conv["conversation_id"],
        "title": conv.get("title") or "New conversation",
        "created_at": conv["created_at"].isoformat(),
        "updated_at": conv["updated_at"].isoformat(),
        "message_count": conv.get("message_count", 0),
    }


def serialize_message(msg: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "message_id": msg["message_id"],
        "conversation_id": msg["conversation_id"],
        "role": msg["role"],
        "content": msg["content"],
        "created_at": msg["created_at"].isoformat(),
    }


async def _recent_messages(conversation_id: str, limit: int) -> List[Dict[str, str]]:
    cursor = db.ai_messages.find(
        {"conversation_id": conversation_id},
        {"_id": 0, "role": 1, "content": 1},
    ).sort("created_at", -1).limit(limit * 2)
    docs = await cursor.to_list(length=limit * 2)
    docs.reverse()
    return [{"role": d["role"], "content": d["content"]} for d in docs]


async def _memory_refresh(user_id: str, conversation_id: str) -> None:
    """Background task: refresh the user's long-term coaching memory."""
    user = await db.users.find_one({"user_id": user_id}, {"_id": 0})
    if not user:
        return
    recent = await _recent_messages(conversation_id, HISTORY_TURN_LIMIT)
    summary = await summarize_memory(user.get("ai_memory") or {}, recent, conversation_id)
    if not summary:
        return
    await db.users.update_one({"user_id": user_id}, {"$set": {"ai_memory": summary}})


@api.get("/ai/config")
async def ai_config(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    tier = user.get("subscription_tier", "free")
    return {
        "subscription": tier_snapshot(tier),
        "actions": ACTION_SCHEMAS,
        "coach_name": "Forge AI",
        "suggested_prompts": [
            "Build me a 3-day plan I can start this week",
            "How should I warm up before a heavy session?",
            "I only have 20 minutes today — what should I do?",
            "How do I stay consistent when I travel?",
        ],
    }


@api.get("/ai/conversations")
async def list_conversations(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    cursor = db.ai_conversations.find({"user_id": user["user_id"]}, {"_id": 0}).sort("updated_at", -1).limit(50)
    conversations = [serialize_conversation(c) for c in await cursor.to_list(length=50)]
    return {"conversations": conversations}


@api.post("/ai/conversations")
async def create_conversation(payload: ConversationCreate,
                              authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    now = datetime.now(timezone.utc)
    conv = {
        "conversation_id": f"conv_{uuid.uuid4().hex[:12]}",
        "user_id": user["user_id"],
        "title": payload.title or "New conversation",
        "created_at": now,
        "updated_at": now,
        "message_count": 0,
    }
    await db.ai_conversations.insert_one(conv)
    return {"conversation": serialize_conversation(conv)}


@api.get("/ai/conversations/{conversation_id}")
async def get_conversation(conversation_id: str,
                           authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    conv = await db.ai_conversations.find_one(
        {"conversation_id": conversation_id, "user_id": user["user_id"]}, {"_id": 0}
    )
    if not conv:
        raise HTTPException(404, "Conversation not found")
    cursor = db.ai_messages.find(
        {"conversation_id": conversation_id}, {"_id": 0}
    ).sort("created_at", 1)
    messages = [serialize_message(m) for m in await cursor.to_list(length=500)]
    return {"conversation": serialize_conversation(conv), "messages": messages}


@api.delete("/ai/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str,
                              authorization: Optional[str] = Header(default=None)) -> Dict[str, str]:
    user = await current_user(authorization)
    result = await db.ai_conversations.delete_one(
        {"conversation_id": conversation_id, "user_id": user["user_id"]}
    )
    if result.deleted_count == 0:
        raise HTTPException(404, "Conversation not found")
    await db.ai_messages.delete_many({"conversation_id": conversation_id})
    return {"message": "Conversation deleted"}


@api.post("/ai/chat")
async def ai_chat(payload: ChatRequest, background: BackgroundTasks,
                  authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    now = datetime.now(timezone.utc)

    # Resolve or create the conversation.
    conv: Optional[Dict[str, Any]] = None
    if payload.conversation_id:
        conv = await db.ai_conversations.find_one(
            {"conversation_id": payload.conversation_id, "user_id": user["user_id"]}, {"_id": 0}
        )
        if not conv:
            raise HTTPException(404, "Conversation not found")
    if not conv:
        conv = {
            "conversation_id": f"conv_{uuid.uuid4().hex[:12]}",
            "user_id": user["user_id"],
            "title": payload.message[:48] + ("…" if len(payload.message) > 48 else ""),
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
        }
        await db.ai_conversations.insert_one(dict(conv))

    # Persist the user's message first — history-first, LLM second — so a
    # provider failure never eats the user's input.
    user_msg = {
        "message_id": f"msg_{uuid.uuid4().hex[:12]}",
        "conversation_id": conv["conversation_id"],
        "user_id": user["user_id"],
        "role": "user",
        "content": payload.message,
        "created_at": now,
    }
    await db.ai_messages.insert_one(dict(user_msg))

    # Build context and call the model.
    recent = await _recent_messages(conv["conversation_id"], HISTORY_TURN_LIMIT)
    # Drop the just-inserted user message from history (we pass it as the turn).
    if recent and recent[-1]["role"] == "user" and recent[-1]["content"] == payload.message:
        recent = recent[:-1]
    ctx = ForgeContext(
        user_id=user["user_id"],
        profile=user,
        memory=user.get("ai_memory") or {},
        subscription_tier=user.get("subscription_tier", "free"),
        recent_messages=recent,
    )
    try:
        reply_text = await generate_reply(ctx, payload.message, conv["conversation_id"])
    except Exception as exc:  # pragma: no cover — provider errors
        logger.exception("Forge AI generation failed")
        raise HTTPException(502, f"Forge AI is unavailable right now: {exc}") from exc

    assistant_msg = {
        "message_id": f"msg_{uuid.uuid4().hex[:12]}",
        "conversation_id": conv["conversation_id"],
        "user_id": user["user_id"],
        "role": "assistant",
        "content": reply_text,
        "created_at": datetime.now(timezone.utc),
    }
    await db.ai_messages.insert_one(dict(assistant_msg))

    new_count = (conv.get("message_count", 0) or 0) + 2
    await db.ai_conversations.update_one(
        {"conversation_id": conv["conversation_id"]},
        {"$set": {"updated_at": assistant_msg["created_at"], "message_count": new_count}},
    )

    # Bump the user's total message count and, on interval, refresh memory.
    new_user_msg_total = (user.get("ai_message_count") or 0) + 1
    await db.users.update_one(
        {"user_id": user["user_id"]}, {"$set": {"ai_message_count": new_user_msg_total}}
    )
    if new_user_msg_total % MEMORY_SUMMARY_EVERY == 0:
        background.add_task(_memory_refresh, user["user_id"], conv["conversation_id"])

    return {
        "conversation": serialize_conversation(
            {**conv, "updated_at": assistant_msg["created_at"], "message_count": new_count}
        ),
        "user_message": serialize_message(user_msg),
        "assistant_message": serialize_message(assistant_msg),
    }


# ---------------------------------------------------------------------------
# App wiring
# ---------------------------------------------------------------------------
app.include_router(api)
app.add_middleware(CORSMiddleware, allow_credentials=True, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])


@app.on_event("shutdown")
async def shutdown_db_client() -> None:
    client.close()
