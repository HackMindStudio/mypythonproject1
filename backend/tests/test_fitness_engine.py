"""Step 3 Fitness Engine — backend API coverage."""
import os
import time
import uuid

import pytest
import requests


BASE_URL = os.environ["EXPO_PUBLIC_BACKEND_URL"].rstrip("/")


# ---------------------------------------------------------------------------
# Fixtures: user with completed onboarding + auth header
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def beginner_user():
    email = f"TEST_fit_{uuid.uuid4().hex[:8]}@example.com"
    password = "TestPassword123!"
    r = requests.post(f"{BASE_URL}/api/auth/register",
                      json={"email": email, "password": password, "name": "TEST Fit"},
                      timeout=15)
    assert r.status_code == 200, r.text
    token = r.json()["session_token"]
    headers = {"Authorization": f"Bearer {token}"}
    # Complete onboarding as Beginner (needed for gating)
    profile = {
        "name": "TEST Fit", "age": 30, "height": "175 cm", "weight": "75 kg",
        "country": "US", "goal": "General Fitness",
        "experience": "Beginner", "diet": "Balanced",
    }
    p = requests.put(f"{BASE_URL}/api/profile", json=profile, headers=headers, timeout=15)
    assert p.status_code == 200, p.text
    return {"token": token, "headers": headers, "email": email}


@pytest.fixture(scope="module")
def advanced_user():
    email = f"TEST_fit_adv_{uuid.uuid4().hex[:8]}@example.com"
    r = requests.post(f"{BASE_URL}/api/auth/register",
                      json={"email": email, "password": "TestPassword123!",
                            "name": "TEST Adv"}, timeout=15)
    assert r.status_code == 200
    token = r.json()["session_token"]
    h = {"Authorization": f"Bearer {token}"}
    requests.put(f"{BASE_URL}/api/profile", headers=h, timeout=15, json={
        "name": "TEST Adv", "age": 30, "height": "180 cm", "weight": "80 kg",
        "country": "US", "goal": "Muscle Gain", "experience": "Advanced",
        "diet": "Balanced",
    }).raise_for_status()
    return {"headers": h}


# ---------------------------------------------------------------------------
# Auth gating
# ---------------------------------------------------------------------------
def test_fitness_endpoints_require_auth():
    for path in ("/api/fitness/catalog", "/api/fitness/recovery",
                 "/api/fitness/workouts", "/api/fitness/assessments",
                 "/api/fitness/progress"):
        r = requests.get(f"{BASE_URL}{path}", timeout=15)
        assert r.status_code == 401, f"{path} => {r.status_code}"


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------
def test_catalog_shape(beginner_user):
    r = requests.get(f"{BASE_URL}/api/fitness/catalog",
                     headers=beginner_user["headers"], timeout=15)
    assert r.status_code == 200
    data = r.json()
    assert len(data["exercises"]) == 60, f"expected 60, got {len(data['exercises'])}"
    assert len(data["splits"]) == 5
    assert {s["id"] for s in data["splits"]} == {
        "full_body", "one_per_day", "two_per_day", "ppl", "ai_recommended"}
    for s in data["splits"]:
        assert "muscles_by_day" in s
        assert "days_per_week" in s and isinstance(s["days_per_week"], int)
    assert len(data["muscles"]) == 10
    assert data["equipment_tiers"] == ["none", "bands", "dumbbells", "home_gym", "full_gym"]


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------
def test_generate_full_body_dumbbells(beginner_user):
    r = requests.post(f"{BASE_URL}/api/fitness/workouts/generate",
                      headers=beginner_user["headers"], timeout=15,
                      json={"split_id": "full_body", "target_minutes": 45,
                            "equipment": "dumbbells"})
    assert r.status_code == 200, r.text
    w = r.json()["workout"]
    assert w["status"] == "planned"
    assert w["muscles_planned"], "muscles_planned should not be empty"
    # Full-body rotation day 0 covers chest/back/legs/shoulders/abs
    assert set(w["muscles_planned"]) & {"chest", "back", "legs"}
    assert w["exercises_planned"], "at least one exercise expected"
    for ex in w["exercises_planned"]:
        assert ex["exercise_id"]
        assert isinstance(ex["sets"], int) and ex["sets"] >= 1
        assert ex["reps"]
        assert isinstance(ex["rest_seconds"], int)
        assert ex["instructions"]
        assert ex["common_mistakes"] is not None


def test_generate_respects_beginner_difficulty(beginner_user):
    r = requests.post(f"{BASE_URL}/api/fitness/workouts/generate",
                      headers=beginner_user["headers"], timeout=15,
                      json={"split_id": "ppl", "target_minutes": 60,
                            "equipment": "full_gym"})
    assert r.status_code == 200
    for ex in r.json()["workout"]["exercises_planned"]:
        assert ex["difficulty"] == "beginner", ex


def test_generate_respects_equipment_none(beginner_user):
    r = requests.post(f"{BASE_URL}/api/fitness/workouts/generate",
                      headers=beginner_user["headers"], timeout=15,
                      json={"split_id": "full_body", "target_minutes": 30,
                            "equipment": "none"})
    assert r.status_code == 200
    for ex in r.json()["workout"]["exercises_planned"]:
        assert ex["equipment"] == "none", ex


# ---------------------------------------------------------------------------
# Lifecycle: start / complete / history / recovery
# ---------------------------------------------------------------------------
def test_workout_lifecycle_and_recovery(advanced_user):
    h = advanced_user["headers"]
    # generate
    g = requests.post(f"{BASE_URL}/api/fitness/workouts/generate", headers=h, timeout=15,
                     json={"split_id": "full_body", "target_minutes": 45,
                           "equipment": "dumbbells"})
    assert g.status_code == 200
    wid = g.json()["workout"]["workout_id"]

    # start
    s = requests.post(f"{BASE_URL}/api/fitness/workouts/{wid}/start", headers=h, timeout=15)
    assert s.status_code == 200
    assert s.json()["workout"]["status"] == "in_progress"
    assert s.json()["workout"]["started_at"]

    # cannot start twice
    s2 = requests.post(f"{BASE_URL}/api/fitness/workouts/{wid}/start", headers=h, timeout=15)
    assert s2.status_code == 400

    # complete with logs — use chest exercise so recovery reflects chest
    planned = g.json()["workout"]["exercises_planned"]
    chest_ex = next((e for e in planned if e["target_muscle"] == "chest"), planned[0])
    complete_payload = {
        "exercises_completed": [{
            "exercise_id": chest_ex["exercise_id"],
            "sets": [{"reps": 10}, {"reps": 9}, {"reps": 8}],
            "skipped": False,
        }],
        "soreness_report": {"chest": 3, "invalid_muscle": 9, "legs": 99},
        "duration_seconds": 1800,
    }
    c = requests.post(f"{BASE_URL}/api/fitness/workouts/{wid}/complete",
                      headers=h, timeout=15, json=complete_payload)
    assert c.status_code == 200, c.text
    done = c.json()["workout"]
    assert done["status"] == "completed"
    assert done["duration_seconds"] == 1800
    assert "chest" in done["muscles_trained"]
    assert done["exercises_completed"][0]["sets"] == [
        {"reps": 10}, {"reps": 9}, {"reps": 8}]

    # cannot complete twice
    c2 = requests.post(f"{BASE_URL}/api/fitness/workouts/{wid}/complete",
                       headers=h, timeout=15, json=complete_payload)
    assert c2.status_code == 400

    # recovery reflects chest not-ready
    rec = requests.get(f"{BASE_URL}/api/fitness/recovery", headers=h, timeout=15)
    assert rec.status_code == 200
    chest = rec.json()["recovery"]["chest"]
    assert chest["ready"] is False
    # baseline 48h + (3-1)*6h = 60h ballpark; allow slack
    assert 40 <= chest["hours_remaining"] <= 80, chest
    # legs soreness 99 must have been clamped to 5 (still not ready)
    # (legs will show up because chest_ex may include secondary muscles or not; we only assert chest fully.)


def test_history_isolates_users(advanced_user, beginner_user):
    hist_adv = requests.get(f"{BASE_URL}/api/fitness/workouts",
                            headers=advanced_user["headers"], timeout=15).json()
    hist_beg = requests.get(f"{BASE_URL}/api/fitness/workouts",
                            headers=beginner_user["headers"], timeout=15).json()
    adv_ids = {w["workout_id"] for w in hist_adv["workouts"]}
    beg_ids = {w["workout_id"] for w in hist_beg["workouts"]}
    # advanced user should have workouts, and none should leak into beginner user
    assert adv_ids
    assert adv_ids.isdisjoint(beg_ids)
    # newest-first
    dates = [w["created_at"] for w in hist_adv["workouts"]]
    assert dates == sorted(dates, reverse=True)


# ---------------------------------------------------------------------------
# Assessments + Progress
# ---------------------------------------------------------------------------
def test_assessments_create_list_and_progress(beginner_user):
    h = beginner_user["headers"]
    payload = {"marker": "baseline", "pushups_1min": 20, "squats_1min": 30,
               "plank_seconds": 45, "run_1km_seconds": 360, "weight_kg": 75.5}
    ok = requests.post(f"{BASE_URL}/api/fitness/assessments", headers=h,
                       json=payload, timeout=15)
    assert ok.status_code == 200
    body = ok.json()["assessment"]
    assert body["pushups_1min"] == 20
    assert body["weight_kg"] == 75.5

    # invalid marker
    bad = requests.post(f"{BASE_URL}/api/fitness/assessments", headers=h,
                       json={**payload, "marker": "month_2"}, timeout=15)
    assert bad.status_code == 400

    lst = requests.get(f"{BASE_URL}/api/fitness/assessments", headers=h, timeout=15)
    assert lst.status_code == 200
    data = lst.json()
    assert data["markers"] == ["baseline", "month_1", "month_3", "month_6", "year_1"]
    assert any(a["marker"] == "baseline" for a in data["assessments"])

    prog = requests.get(f"{BASE_URL}/api/fitness/progress", headers=h, timeout=15)
    assert prog.status_code == 200
    pd = prog.json()
    assert pd["baseline"]["pushups_1min"] == 20
    assert "deltas" in pd and set(pd["deltas"].keys()) == {
        "pushups_1min", "squats_1min", "plank_seconds", "run_1km_seconds", "weight_kg"}
    assert isinstance(pd["consistency_last_4_weeks"], int)
    assert isinstance(pd["weekly_average"], (int, float))


# ---------------------------------------------------------------------------
# Regression: existing endpoints + AI chat live call
# ---------------------------------------------------------------------------
def test_step1_step2_endpoints_regression(beginner_user):
    h = beginner_user["headers"]
    for path in ("/api/auth/me", "/api/ai/config", "/api/ai/conversations"):
        r = requests.get(f"{BASE_URL}{path}", headers=h, timeout=15)
        assert r.status_code == 200, f"{path} => {r.status_code}"


def test_ai_chat_live_regression(beginner_user):
    start = time.time()
    r = requests.post(f"{BASE_URL}/api/ai/chat",
                      headers=beginner_user["headers"], timeout=45,
                      json={"message": "In one sentence, give me a warm-up tip."})
    assert r.status_code == 200, r.text
    assert (time.time() - start) < 40
    body = r.json()
    assert body["assistant_message"]["content"].strip()
