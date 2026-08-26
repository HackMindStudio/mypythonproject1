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
from fitness_engine import (  # noqa: E402  pylint: disable=wrong-import-position
    EQUIPMENT_TIERS,
    EXERCISES,
    EXERCISE_BY_ID,
    MUSCLES,
    SPLITS,
    SPLIT_BY_ID,
    GenerationInput,
    fitness_snapshot_for_ai,
    generate_workout,
    recovery_snapshot,
)
from security import (  # noqa: E402  pylint: disable=wrong-import-position
    daily_bucket_key,
    login_throttle,
    quota_state,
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


class GenerateWorkoutRequest(BaseModel):
    split_id: str
    target_minutes: int = Field(ge=15, le=120)
    equipment: str  # one of EQUIPMENT_TIERS


class SetLog(BaseModel):
    reps: Optional[int] = None
    load: Optional[float] = None
    seconds: Optional[int] = None


class ExerciseLog(BaseModel):
    exercise_id: str
    sets: List[SetLog] = Field(default_factory=list)
    skipped: bool = False


class CompleteWorkoutRequest(BaseModel):
    exercises_completed: List[ExerciseLog] = Field(default_factory=list)
    soreness_report: Dict[str, int] = Field(default_factory=dict)
    duration_seconds: int = Field(ge=0)


class AssessmentSubmit(BaseModel):
    marker: str  # baseline | month_1 | month_3 | month_6 | year_1
    pushups_1min: Optional[int] = None
    squats_1min: Optional[int] = None
    plank_seconds: Optional[int] = None
    run_1km_seconds: Optional[int] = None
    weight_kg: Optional[float] = None
    measurements: Dict[str, float] = Field(default_factory=dict)  # e.g. {"waist": 82}


ASSESSMENT_MARKERS = ("baseline", "month_1", "month_3", "month_6", "year_1")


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
    await db.fitness_workouts.create_index([("user_id", 1), ("created_at", -1)])
    await db.fitness_workouts.create_index([("user_id", 1), ("status", 1), ("completed_at", -1)])
    await db.fitness_assessments.create_index([("user_id", 1), ("recorded_at", 1)])


# ---------------------------------------------------------------------------
# Health / Auth
# ---------------------------------------------------------------------------
@api.get("/")
async def root() -> Dict[str, str]:
    return {"message": "BodyForge API ready"}


@api.post("/auth/register")
async def register(payload: EmailAuth) -> Dict[str, Any]:
    email = payload.email.lower()
    existing = await db.users.find_one({"email": email}, {"_id": 0})
    if existing:
        # SEC-003: do not reveal whether the account already exists.
        return {
            "session_token": None,
            "user": None,
            "message": "If your account is new, it's ready. Please sign in.",
        }
    user = new_user_document(
        email,
        name=payload.name or email.split("@")[0].title(),
        password_hash=bcrypt.hashpw(payload.password.encode(), bcrypt.gensalt()).decode(),
    )
    await db.users.insert_one(user)
    return await issue_session(user)


@api.post("/auth/login")
async def login(payload: EmailAuth) -> Dict[str, Any]:
    email = payload.email.lower()
    allowed, retry_after = login_throttle.check(email)
    if not allowed:
        raise HTTPException(
            429,
            "Too many login attempts. Try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if not user or not user.get("password_hash") or not bcrypt.checkpw(
        payload.password.encode(), user["password_hash"].encode()
    ):
        login_throttle.record_failure(email)
        raise HTTPException(401, "Invalid email or password")
    login_throttle.reset(email)
    return await issue_session(user)


@api.post("/auth/logout")
async def logout(authorization: Optional[str] = Header(default=None)) -> Dict[str, str]:
    # SEC-002: revoke the server-side session so a captured token can't outlive logout.
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
        await db.user_sessions.delete_one({"session_token": token})
    return {"message": "Signed out"}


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
    _, used, limit = quota_state(user)
    return {
        "subscription": tier_snapshot(tier),
        "actions": ACTION_SCHEMAS,
        "coach_name": "Forge AI",
        "quota": {
            "used_today": used,
            "daily_limit": limit,
            "remaining": None if not limit else max(0, limit - used),
        },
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

    # SEC-001: enforce the per-tier daily quota BEFORE spending provider tokens.
    today, count_used, limit = quota_state(user)
    if limit and count_used >= limit:
        raise HTTPException(
            429,
            f"Daily Forge AI limit reached ({limit} messages). Upgrade or try again tomorrow.",
        )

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
        fitness_snapshot=await _fitness_snapshot_for_user(user["user_id"]),
    )
    try:
        reply_text = await generate_reply(ctx, payload.message, conv["conversation_id"])
    except Exception:
        # SEC-004: never surface provider internals to the client.
        logger.exception("Forge AI generation failed")
        raise HTTPException(502, "Forge AI is unavailable right now. Please try again in a moment.")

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

    # SEC-001: bump the daily quota bucket + all-time counter atomically.
    new_user_msg_total = (user.get("ai_message_count") or 0) + 1
    await db.users.update_one(
        {"user_id": user["user_id"]},
        {"$set": {
            "ai_message_count": new_user_msg_total,
            "ai_quota": {"bucket": today, "count": count_used + 1},
        }},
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
# Fitness Engine
# ---------------------------------------------------------------------------
def serialize_workout(w: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "workout_id": w["workout_id"],
        "status": w.get("status", "planned"),
        "split_id": w.get("split_id"),
        "split_label": w.get("split_label"),
        "muscles_planned": w.get("muscles_planned", []),
        "muscles_trained": w.get("muscles_trained", []),
        "exercises_planned": w.get("exercises_planned", []),
        "exercises_completed": w.get("exercises_completed", []),
        "target_minutes": w.get("target_minutes"),
        "duration_seconds": w.get("duration_seconds"),
        "equipment": w.get("equipment"),
        "goal": w.get("goal"),
        "experience": w.get("experience"),
        "volume_note": w.get("volume_note"),
        "created_at": (w.get("created_at") or datetime.now(timezone.utc)).isoformat()
                       if isinstance(w.get("created_at"), datetime) else w.get("created_at"),
        "started_at": w["started_at"].isoformat() if isinstance(w.get("started_at"), datetime) else w.get("started_at"),
        "completed_at": w["completed_at"].isoformat() if isinstance(w.get("completed_at"), datetime) else w.get("completed_at"),
    }


async def _recent_workouts(user_id: str, limit: int = 10) -> List[Dict[str, Any]]:
    cursor = db.fitness_workouts.find(
        {"user_id": user_id, "status": "completed"}, {"_id": 0}
    ).sort("completed_at", -1).limit(limit)
    return await cursor.to_list(length=limit)


async def _prior_logs_by_exercise(user_id: str) -> Dict[str, List[Dict[str, Any]]]:
    workouts = await _recent_workouts(user_id, limit=6)
    logs: Dict[str, List[Dict[str, Any]]] = {}
    # oldest first, so progression_target reads the last entry as most recent
    for w in reversed(workouts):
        for entry in (w.get("exercises_completed") or []):
            if entry.get("skipped"):
                continue
            logs.setdefault(entry["exercise_id"], []).append(entry)
    return logs


async def _fitness_snapshot_for_user(user_id: str) -> Optional[Dict[str, Any]]:
    recent = await _recent_workouts(user_id, limit=3)
    if not recent:
        # still surface active split & assessment if present
        pass
    user = await db.users.find_one({"user_id": user_id}, {"_id": 0, "active_split_id": 1})
    latest_assessment = await db.fitness_assessments.find_one(
        {"user_id": user_id}, {"_id": 0}, sort=[("recorded_at", -1)]
    )
    snapshot = fitness_snapshot_for_ai(
        user_id=user_id,
        recent_workouts=recent,
        latest_assessment=latest_assessment,
        active_split_id=(user or {}).get("active_split_id"),
    )
    return snapshot


@api.get("/fitness/catalog")
async def fitness_catalog(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    await current_user(authorization)
    return {
        "exercises": EXERCISES,
        "splits": [
            {k: v for k, v in s.items() if k != "rotation"} | {
                "days_per_week": s["days_per_week"],
                "muscles_by_day": s.get("rotation") or [],
            }
            for s in SPLITS
        ],
        "muscles": MUSCLES,
        "equipment_tiers": EQUIPMENT_TIERS,
    }


@api.post("/fitness/workouts/generate")
async def workouts_generate(payload: GenerateWorkoutRequest,
                            authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    if payload.split_id not in SPLIT_BY_ID:
        raise HTTPException(400, "Unknown split")
    if payload.equipment not in EQUIPMENT_TIERS:
        raise HTTPException(400, "Unknown equipment tier")
    if not user.get("onboarding_complete"):
        raise HTTPException(400, "Complete onboarding before generating a workout")

    # Determine day_index from prior workouts on this split.
    prior_count = await db.fitness_workouts.count_documents(
        {"user_id": user["user_id"], "split_id": payload.split_id, "status": "completed"}
    )
    recent = await _recent_workouts(user["user_id"], limit=10)
    prior_logs = await _prior_logs_by_exercise(user["user_id"])

    plan = generate_workout(GenerationInput(
        user_id=user["user_id"],
        goal=user.get("goal") or "General Fitness",
        experience=user.get("experience") or "Beginner",
        equipment=payload.equipment,
        target_minutes=payload.target_minutes,
        split_id=payload.split_id,
        day_index=prior_count,
        recent_workouts=recent,
        prior_logs_by_exercise=prior_logs,
    ))

    workout = {
        "workout_id": f"wkt_{uuid.uuid4().hex[:12]}",
        "user_id": user["user_id"],
        "status": "planned",
        "split_id": plan["split_id"],
        "split_label": plan["split_label"],
        "muscles_planned": plan["muscles_planned"],
        "exercises_planned": plan["exercises"],
        "target_minutes": plan["target_minutes"],
        "equipment": plan["equipment"],
        "goal": plan["goal"],
        "experience": plan["experience"],
        "volume_note": plan["volume_note"],
        "day_index": plan["day_index"],
        "created_at": datetime.now(timezone.utc),
    }
    await db.fitness_workouts.insert_one(dict(workout))
    # Remember the active split for AI context
    await db.users.update_one(
        {"user_id": user["user_id"]}, {"$set": {"active_split_id": payload.split_id}}
    )
    return {"workout": serialize_workout(workout)}


@api.post("/fitness/workouts/{workout_id}/start")
async def workouts_start(workout_id: str,
                         authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    workout = await db.fitness_workouts.find_one(
        {"workout_id": workout_id, "user_id": user["user_id"]}, {"_id": 0}
    )
    if not workout:
        raise HTTPException(404, "Workout not found")
    if workout.get("status") != "planned":
        raise HTTPException(400, "Workout is not in a startable state")
    now = datetime.now(timezone.utc)
    await db.fitness_workouts.update_one(
        {"workout_id": workout_id},
        {"$set": {"status": "in_progress", "started_at": now}},
    )
    updated = await db.fitness_workouts.find_one({"workout_id": workout_id}, {"_id": 0})
    return {"workout": serialize_workout(updated)}


@api.post("/fitness/workouts/{workout_id}/complete")
async def workouts_complete(workout_id: str, payload: CompleteWorkoutRequest,
                            authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    workout = await db.fitness_workouts.find_one(
        {"workout_id": workout_id, "user_id": user["user_id"]}, {"_id": 0}
    )
    if not workout:
        raise HTTPException(404, "Workout not found")
    if workout.get("status") == "completed":
        raise HTTPException(400, "Workout already completed")

    # Validate exercise IDs against catalog to avoid junk data.
    exercises_completed = []
    muscles_trained: set = set()
    for e in payload.exercises_completed:
        catalog = EXERCISE_BY_ID.get(e.exercise_id)
        if not catalog:
            continue
        exercises_completed.append({
            "exercise_id": e.exercise_id,
            "name": catalog["name"],
            "target_muscle": catalog["target_muscle"],
            "sets": [s.model_dump(exclude_none=True) for s in e.sets],
            "skipped": e.skipped,
        })
        if not e.skipped:
            muscles_trained.add(catalog["target_muscle"])
            for m in catalog.get("secondary_muscles", []):
                muscles_trained.add(m)

    # Clamp reported soreness to 0-5
    soreness = {k: max(0, min(5, int(v))) for k, v in payload.soreness_report.items()
                if k in MUSCLES and v is not None}

    now = datetime.now(timezone.utc)
    await db.fitness_workouts.update_one(
        {"workout_id": workout_id},
        {"$set": {
            "status": "completed",
            "completed_at": now,
            "duration_seconds": payload.duration_seconds,
            "exercises_completed": exercises_completed,
            "muscles_trained": sorted(muscles_trained),
            "soreness_report": soreness,
        }},
    )
    updated = await db.fitness_workouts.find_one({"workout_id": workout_id}, {"_id": 0})
    return {"workout": serialize_workout(updated)}


@api.get("/fitness/workouts")
async def workouts_history(
    authorization: Optional[str] = Header(default=None),
    limit: int = 20,
) -> Dict[str, Any]:
    user = await current_user(authorization)
    cursor = db.fitness_workouts.find(
        {"user_id": user["user_id"]}, {"_id": 0}
    ).sort("created_at", -1).limit(max(1, min(limit, 50)))
    workouts = [serialize_workout(w) for w in await cursor.to_list(length=50)]
    return {"workouts": workouts}


@api.get("/fitness/workouts/{workout_id}")
async def workouts_get(workout_id: str,
                       authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    workout = await db.fitness_workouts.find_one(
        {"workout_id": workout_id, "user_id": user["user_id"]}, {"_id": 0}
    )
    if not workout:
        raise HTTPException(404, "Workout not found")
    return {"workout": serialize_workout(workout)}


@api.get("/fitness/recovery")
async def fitness_recovery(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    recent = await _recent_workouts(user["user_id"], limit=10)
    return {"recovery": recovery_snapshot(recent)}


@api.post("/fitness/assessments")
async def assessments_submit(payload: AssessmentSubmit,
                             authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    if payload.marker not in ASSESSMENT_MARKERS:
        raise HTTPException(400, f"marker must be one of {ASSESSMENT_MARKERS}")
    record = payload.model_dump(exclude_none=False)
    record.update({
        "assessment_id": f"asm_{uuid.uuid4().hex[:12]}",
        "user_id": user["user_id"],
        "recorded_at": datetime.now(timezone.utc),
    })
    await db.fitness_assessments.insert_one(dict(record))
    stored = await db.fitness_assessments.find_one(
        {"assessment_id": record["assessment_id"]}, {"_id": 0}
    )
    stored["recorded_at"] = stored["recorded_at"].isoformat()
    return {"assessment": stored}


@api.get("/fitness/assessments")
async def assessments_list(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    cursor = db.fitness_assessments.find(
        {"user_id": user["user_id"]}, {"_id": 0}
    ).sort("recorded_at", 1)
    docs = await cursor.to_list(length=100)
    for d in docs:
        d["recorded_at"] = d["recorded_at"].isoformat() if isinstance(d.get("recorded_at"), datetime) else d.get("recorded_at")
    return {"assessments": docs, "markers": list(ASSESSMENT_MARKERS)}


@api.get("/fitness/progress")
async def fitness_progress(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = await current_user(authorization)
    cursor = db.fitness_assessments.find(
        {"user_id": user["user_id"]}, {"_id": 0}
    ).sort("recorded_at", 1)
    assessments = await cursor.to_list(length=100)
    baseline = next((a for a in assessments if a.get("marker") == "baseline"), None)
    latest = assessments[-1] if assessments else None
    # Consistency: workouts per week over the last 4 weeks.
    since = datetime.now(timezone.utc) - timedelta(days=28)
    completed = await db.fitness_workouts.count_documents({
        "user_id": user["user_id"], "status": "completed", "completed_at": {"$gte": since},
    })

    def delta(field: str) -> Optional[float]:
        if not baseline or not latest or baseline is latest:
            return None
        a = baseline.get(field)
        b = latest.get(field)
        if a is None or b is None:
            return None
        return round(b - a, 2)

    return {
        "baseline": baseline and {
            **baseline,
            "recorded_at": baseline["recorded_at"].isoformat()
            if isinstance(baseline.get("recorded_at"), datetime) else baseline.get("recorded_at"),
        },
        "latest": latest and {
            **latest,
            "recorded_at": latest["recorded_at"].isoformat()
            if isinstance(latest.get("recorded_at"), datetime) else latest.get("recorded_at"),
        },
        "deltas": {
            "pushups_1min":   delta("pushups_1min"),
            "squats_1min":    delta("squats_1min"),
            "plank_seconds":  delta("plank_seconds"),
            "run_1km_seconds": delta("run_1km_seconds"),
            "weight_kg":      delta("weight_kg"),
        },
        "consistency_last_4_weeks": completed,
        "weekly_average": round(completed / 4.0, 2),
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
