"""Smoke coverage for BodyForge public auth and health endpoints."""
import os
import uuid

import requests


BASE_URL = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/")


def test_health_contract():
    response = requests.get(f"{BASE_URL}/api/", timeout=15)
    assert response.status_code == 200
    assert response.json() == {"message": "BodyForge API ready"}


def test_register_login_and_me_contract():
    email = f"TEST_{uuid.uuid4().hex[:10]}@example.com"
    password = "TestPassword123!"
    register = requests.post(
        f"{BASE_URL}/api/auth/register",
        json={"email": email, "password": password, "name": "TEST BodyForge"},
        timeout=15,
    )
    assert register.status_code == 200
    payload = register.json()
    assert payload["user"]["email"] == email.lower()
    assert payload["user"]["onboarding_complete"] is False
    token = payload["session_token"]
    login = requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": password}, timeout=15)
    assert login.status_code == 200
    assert login.json()["user"]["user_id"] == payload["user"]["user_id"]
    me = requests.get(f"{BASE_URL}/api/auth/me", headers={"Authorization": f"Bearer {token}"}, timeout=15)
    assert me.status_code == 200
    assert me.json()["user"]["email"] == email.lower()


def test_forgot_password_acknowledgement():
    response = requests.post(
        f"{BASE_URL}/api/auth/forgot-password",
        json={"email": "unknown-test@example.com"},
        timeout=15,
    )
    assert response.status_code == 200
    assert "reset instructions" in response.json()["message"]


def test_auth_validation_and_unauthorized_contracts():
    invalid = requests.post(f"{BASE_URL}/api/auth/login", json={"email": "bad", "password": "short"}, timeout=15)
    assert invalid.status_code == 422
    unauthorized = requests.get(f"{BASE_URL}/api/auth/me", timeout=15)
    assert unauthorized.status_code == 401