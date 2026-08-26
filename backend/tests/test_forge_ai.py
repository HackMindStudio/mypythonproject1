"""Forge AI endpoints — end-to-end coverage against the public preview."""
import os
import time
import uuid

import pytest
import requests


BASE_URL = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/")
TIMEOUT = 40  # LLM calls can take a while


# ---------------------------------------------------------------------------
# Fixtures — one shared onboarded user for the whole module
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def auth():
    email = f"forge_test_{uuid.uuid4().hex[:10]}@example.com"
    password = "Password123!"
    r = requests.post(
        f"{BASE_URL}/api/auth/register",
        json={"email": email, "password": password, "name": "TEST Forge"},
        timeout=15,
    )
    assert r.status_code == 200, r.text
    payload = r.json()
    token = payload["session_token"]
    user = payload["user"]
    # Onboarding
    profile = {
        "name": "TEST Forge",
        "age": 30,
        "height": "5'10\"",
        "weight": "170lb",
        "country": "USA",
        "goal": "Muscle Gain",
        "experience": "Intermediate",
        "diet": "Non-Vegetarian",
    }
    r = requests.put(
        f"{BASE_URL}/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json=profile,
        timeout=15,
    )
    assert r.status_code == 200, r.text
    assert r.json()["user"]["onboarding_complete"] is True
    return {"token": token, "user": user, "email": email, "password": password}


# ---------------------------------------------------------------------------
# Auth guards — every AI route must reject missing tokens
# ---------------------------------------------------------------------------
class TestAIAuthGuards:
    def test_config_requires_auth(self):
        r = requests.get(f"{BASE_URL}/api/ai/config", timeout=15)
        assert r.status_code == 401

    def test_list_requires_auth(self):
        r = requests.get(f"{BASE_URL}/api/ai/conversations", timeout=15)
        assert r.status_code == 401

    def test_create_requires_auth(self):
        r = requests.post(f"{BASE_URL}/api/ai/conversations", json={}, timeout=15)
        assert r.status_code == 401

    def test_chat_requires_auth(self):
        r = requests.post(f"{BASE_URL}/api/ai/chat", json={"message": "hi"}, timeout=15)
        assert r.status_code == 401


# ---------------------------------------------------------------------------
# Registration defaults — ai_memory + subscription_tier
# ---------------------------------------------------------------------------
class TestRegistrationDefaults:
    def test_registered_user_has_free_tier(self, auth):
        r = requests.get(
            f"{BASE_URL}/api/auth/me",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 200
        u = r.json()["user"]
        assert u.get("subscription_tier") == "free"


# ---------------------------------------------------------------------------
# /api/ai/config
# ---------------------------------------------------------------------------
class TestAIConfig:
    def test_config_shape(self, auth):
        r = requests.get(
            f"{BASE_URL}/api/ai/config",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 200
        body = r.json()
        assert body["coach_name"] == "Forge AI"
        assert body["subscription"]["tier"] == "free"
        assert body["subscription"]["label"] == "Free"
        assert isinstance(body["actions"], list) and len(body["actions"]) >= 3
        for a in body["actions"]:
            assert {"name", "label", "description", "requires_tier"} <= set(a.keys())
        assert isinstance(body["suggested_prompts"], list)
        assert len(body["suggested_prompts"]) >= 3


# ---------------------------------------------------------------------------
# Conversations CRUD
# ---------------------------------------------------------------------------
class TestConversationCRUD:
    def test_create_empty_conversation(self, auth):
        r = requests.post(
            f"{BASE_URL}/api/ai/conversations",
            headers={"Authorization": f"Bearer {auth['token']}"},
            json={"title": "TEST manual"},
            timeout=15,
        )
        assert r.status_code == 200
        conv = r.json()["conversation"]
        assert conv["title"] == "TEST manual"
        assert conv["message_count"] == 0
        auth["manual_conv_id"] = conv["conversation_id"]

    def test_get_empty_conversation(self, auth):
        cid = auth["manual_conv_id"]
        r = requests.get(
            f"{BASE_URL}/api/ai/conversations/{cid}",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 200
        body = r.json()
        assert body["conversation"]["conversation_id"] == cid
        assert body["messages"] == []

    def test_list_contains_conversation(self, auth):
        r = requests.get(
            f"{BASE_URL}/api/ai/conversations",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 200
        ids = [c["conversation_id"] for c in r.json()["conversations"]]
        assert auth["manual_conv_id"] in ids


# ---------------------------------------------------------------------------
# Chat — live OpenAI call via emergentintegrations
# ---------------------------------------------------------------------------
class TestChatFlow:
    def test_first_turn_creates_conversation(self, auth):
        r = requests.post(
            f"{BASE_URL}/api/ai/chat",
            headers={"Authorization": f"Bearer {auth['token']}"},
            json={"message": "Give me one short warm-up tip."},
            timeout=TIMEOUT,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["conversation"]["message_count"] == 2
        assert body["user_message"]["role"] == "user"
        assert body["assistant_message"]["role"] == "assistant"
        assert isinstance(body["assistant_message"]["content"], str)
        assert len(body["assistant_message"]["content"].strip()) > 0
        auth["chat_conv_id"] = body["conversation"]["conversation_id"]

    def test_second_turn_continues_and_increments(self, auth):
        cid = auth["chat_conv_id"]
        r = requests.post(
            f"{BASE_URL}/api/ai/chat",
            headers={"Authorization": f"Bearer {auth['token']}"},
            json={"message": "Thanks — one more tip please.", "conversation_id": cid},
            timeout=TIMEOUT,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["conversation"]["conversation_id"] == cid
        assert body["conversation"]["message_count"] == 4

    def test_conversation_messages_ordered(self, auth):
        cid = auth["chat_conv_id"]
        r = requests.get(
            f"{BASE_URL}/api/ai/conversations/{cid}",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 200
        msgs = r.json()["messages"]
        assert len(msgs) == 4
        roles = [m["role"] for m in msgs]
        assert roles == ["user", "assistant", "user", "assistant"]
        # ascending created_at
        for a, b in zip(msgs, msgs[1:]):
            assert a["created_at"] <= b["created_at"]


# ---------------------------------------------------------------------------
# Deletion + cross-user isolation
# ---------------------------------------------------------------------------
class TestConversationDelete:
    def test_delete_conversation_and_messages(self, auth):
        # Create a fresh conversation with one exchange so this test is
        # self-contained even under xdist parallel workers.
        r = requests.post(
            f"{BASE_URL}/api/ai/chat",
            headers={"Authorization": f"Bearer {auth['token']}"},
            json={"message": "One-line test message for delete."},
            timeout=TIMEOUT,
        )
        assert r.status_code == 200, r.text
        cid = r.json()["conversation"]["conversation_id"]
        r = requests.delete(
            f"{BASE_URL}/api/ai/conversations/{cid}",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 200
        # GET should now 404
        r2 = requests.get(
            f"{BASE_URL}/api/ai/conversations/{cid}",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r2.status_code == 404

    def test_other_users_conversation_returns_404(self, auth):
        # Create a second user and one conversation, then attempt to delete
        # with the first user's token.
        email = f"forge_test_{uuid.uuid4().hex[:10]}@example.com"
        r = requests.post(
            f"{BASE_URL}/api/auth/register",
            json={"email": email, "password": "Password123!", "name": "TEST Other"},
            timeout=15,
        )
        assert r.status_code == 200
        other_token = r.json()["session_token"]
        r = requests.post(
            f"{BASE_URL}/api/ai/conversations",
            headers={"Authorization": f"Bearer {other_token}"},
            json={"title": "TEST other"},
            timeout=15,
        )
        assert r.status_code == 200
        other_cid = r.json()["conversation"]["conversation_id"]
        # First user cannot see or delete it
        r = requests.delete(
            f"{BASE_URL}/api/ai/conversations/{other_cid}",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 404
        r = requests.get(
            f"{BASE_URL}/api/ai/conversations/{other_cid}",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Regression — Step 1 flows
# ---------------------------------------------------------------------------
class TestStep1Regression:
    def test_dashboard_still_works(self, auth):
        r = requests.get(
            f"{BASE_URL}/api/dashboard",
            headers={"Authorization": f"Bearer {auth['token']}"},
            timeout=15,
        )
        assert r.status_code == 200
        body = r.json()
        assert "user" in body and body["user"]["email"] == auth["email"]
        assert "weekly_goal" in body

    def test_forgot_password_still_works(self):
        r = requests.post(
            f"{BASE_URL}/api/auth/forgot-password",
            json={"email": "nobody@example.com"},
            timeout=15,
        )
        assert r.status_code == 200

    def test_google_session_rejects_bad_id(self):
        r = requests.post(
            f"{BASE_URL}/api/auth/session",
            json={"session_id": "definitely-not-a-real-session"},
            timeout=20,
        )
        assert r.status_code == 401
