import json
import os
import re
import secrets
import string
import sys
from http.cookies import SimpleCookie

import requests

BASE = os.environ.get("NEXT_PUBLIC_BASE_URL", "https://fitness-forge-web-1.preview.emergentagent.com").rstrip("/")
API = BASE + "/api"


def check(name, condition, detail=""):
    if condition:
        print(f"PASS: {name} {detail}".strip())
        return True
    print(f"FINDING: {name} {detail}".strip())
    return False


def main():
    results = []
    s = requests.Session()
    email = "alex.morgan+" + secrets.token_hex(5) + "@example.com"
    password = "ForgeStrong9!"
    try:
        r = s.get(API + "/health", timeout=20)
        results.append(check("GET /health status", r.status_code == 200, str(r.status_code)))
        results.append(check("GET /health JSON", r.headers.get("content-type", "").startswith("application/json") and r.json().get("ok") is True))

        r = s.post(API + "/auth/signup", json={"name": "Alex Morgan", "email": email, "password": password}, timeout=20)
        data = r.json()
        results.append(check("signup succeeds", r.status_code == 200 and "user" in data, str(r.status_code)))
        results.append(check("signup issues session cookie", "bodyforge_session" in s.cookies or "bodyforge_session" in r.cookies))
        results.append(check("signup response JSON/no ObjectID", r.headers.get("content-type", "").startswith("application/json") and not re.search(r"ObjectId|\\$oid", r.text, re.I)))

        r = s.get(API + "/auth/me", timeout=20)
        results.append(check("authenticated /auth/me", r.status_code == 200 and r.json().get("user", {}).get("email") == email))

        r = s.post(API + "/auth/signup", json={"name": "Alex Morgan", "email": email, "password": password}, timeout=20)
        results.append(check("duplicate signup rejected", r.status_code == 409))

        bad = requests.Session()
        r = bad.post(API + "/auth/login", json={"email": email, "password": "WrongPass9!"}, timeout=20)
        results.append(check("wrong-password login rejected", r.status_code == 401 and "bodyforge_session" not in bad.cookies))

        r = s.post(API + "/auth/login", json={"email": email, "password": password}, timeout=20)
        results.append(check("successful login", r.status_code == 200 and "bodyforge_session" in s.cookies))

        r = s.post(API + "/onboarding", json={"name": "Alex Morgan", "age": 31, "goal": "muscle_gain", "experience": "intermediate"}, timeout=20)
        results.append(check("protected onboarding", r.status_code == 200 and r.json().get("user", {}).get("onboarding", {}).get("age") == 31))

        r = s.post(API + "/auth/forgot-password", json={"email": email}, timeout=20)
        results.append(check("forgot-password response", r.status_code == 200 and r.json().get("ok") is True))

        r = s.post(API + "/auth/logout", timeout=20)
        results.append(check("logout succeeds", r.status_code == 200 and r.json().get("ok") is True))
        r = s.get(API + "/auth/me", timeout=20)
        results.append(check("/auth/me unauthenticated after logout", r.status_code == 401 and r.json().get("user") is None))

        schema = open("/app/prisma/schema.prisma", encoding="utf-8").read()
        for model in ["User", "Profile", "Progress", "Subscription", "Referral"]:
            results.append(check(f"schema model {model}", re.search(r"model\s+" + model + r"\b", schema) is not None))
        results.append(check("schema Role enum", re.search(r"enum\s+Role\b", schema) is not None and "USER" in schema and "ADMIN" in schema))
    except Exception as exc:
        print(f"FINDING: backend test exception: {exc}")
        return 1
    print(f"RESULT: {sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
