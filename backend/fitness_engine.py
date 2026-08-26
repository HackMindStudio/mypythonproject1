"""BodyForge Fitness Engine.

Contains:
  * Curated exercise database (~60 movements across 10 muscle groups and 5
    equipment tiers).
  * Split definitions (Full Body, 1/Day, 2/Day, PPL, AI Recommended).
  * Muscle recovery model (fixed hours + soreness self-report).
  * Auto-progression rule (bump reps → then a set).
  * Workout generator that respects the user's goal, level, equipment, time
    budget, split, muscle recovery, and prior progression.

The generator is deterministic given the same inputs so tests can pin it.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------
MUSCLES: List[str] = [
    "full_body", "chest", "back", "shoulders", "biceps",
    "triceps", "legs", "abs", "calves", "forearms",
]

EQUIPMENT_TIERS: List[str] = ["none", "bands", "dumbbells", "home_gym", "full_gym"]
# What each tier CAN access (a Full Gym athlete can also do bodyweight moves).
EQUIPMENT_HIERARCHY: Dict[str, List[str]] = {
    "none":     ["none"],
    "bands":    ["none", "bands"],
    "dumbbells": ["none", "bands", "dumbbells"],
    "home_gym":  ["none", "bands", "dumbbells", "home_gym"],
    "full_gym":  ["none", "bands", "dumbbells", "home_gym", "full_gym"],
}

DIFFICULTIES: List[str] = ["beginner", "intermediate", "advanced"]
DIFFICULTY_RANK: Dict[str, int] = {d: i for i, d in enumerate(DIFFICULTIES)}

# Fixed baseline recovery hours per primary muscle.
RECOVERY_HOURS: Dict[str, int] = {
    "full_body": 48,
    "chest":     48,
    "back":      48,
    "shoulders": 48,
    "biceps":    36,
    "triceps":   36,
    "legs":      72,
    "abs":       24,
    "calves":    24,
    "forearms":  24,
}
# Each soreness point (0-5) adds this many hours on top of the baseline.
HOURS_PER_SORENESS_POINT: int = 6


# ---------------------------------------------------------------------------
# Exercise catalog (60 movements).
# ---------------------------------------------------------------------------
def _ex(
    id: str,
    name: str,
    target: str,
    secondary: List[str],
    difficulty: str,
    equipment: str,
    home_gym_ok: bool,
    sets: int,
    reps: str,
    rest_seconds: int,
    instructions: List[str],
    common_mistakes: List[str],
    safety_notes: List[str],
    alternatives: List[str],
) -> Dict[str, Any]:
    return {
        "id": id, "name": name, "target_muscle": target,
        "secondary_muscles": secondary, "difficulty": difficulty,
        "equipment": equipment, "home_gym_ok": home_gym_ok,
        "sets": sets, "reps": reps, "rest_seconds": rest_seconds,
        "instructions": instructions, "common_mistakes": common_mistakes,
        "safety_notes": safety_notes, "alternatives": alternatives,
    }


EXERCISES: List[Dict[str, Any]] = [
    # ---- CHEST (8) ----
    _ex("pushup", "Push-up", "chest", ["triceps", "shoulders"], "beginner", "none", True, 3, "8-15", 60,
        ["Start in a plank with hands under shoulders.", "Lower until chest nearly touches the floor.", "Press through the palms back up."],
        ["Sagging hips", "Flaring elbows past 45°", "Rushing the descent"],
        ["Stop if you feel sharp shoulder pain."],
        ["knee_pushup", "incline_pushup"]),
    _ex("knee_pushup", "Knee Push-up", "chest", ["triceps"], "beginner", "none", True, 3, "10-15", 45,
        ["Kneel with hands under shoulders.", "Lower chest toward the ground.", "Press back up."],
        ["Hips dropping", "Elbows flaring"], ["Keep a straight line from head to knees."],
        ["pushup", "wall_pushup"]),
    _ex("incline_pushup", "Incline Push-up", "chest", ["triceps"], "beginner", "none", True, 3, "10-15", 45,
        ["Place hands on a bench or sturdy surface.", "Lower chest to the edge.", "Press up."],
        ["Bouncing off the bench"], ["Choose a stable surface."], ["pushup", "knee_pushup"]),
    _ex("decline_pushup", "Decline Push-up", "chest", ["triceps", "shoulders"], "intermediate", "none", True, 3, "8-12", 75,
        ["Place feet on a bench, hands on the floor.", "Lower chest to the floor.", "Press up."],
        ["Excessive lower back arch"], ["Skip if wrists hurt."], ["pushup", "dip_bench"]),
    _ex("db_bench_press", "Dumbbell Bench Press", "chest", ["triceps", "shoulders"], "intermediate", "dumbbells", True, 4, "8-12", 90,
        ["Lie on a bench, press dumbbells straight up.", "Lower to mid-chest.", "Press back up."],
        ["Bouncing weights", "Flaring elbows"], ["Use a spotter for heavy sets."], ["pushup", "bb_bench_press"]),
    _ex("db_incline_press", "Incline Dumbbell Press", "chest", ["shoulders"], "intermediate", "dumbbells", True, 3, "8-12", 90,
        ["Set bench at 30-45°.", "Press dumbbells over upper chest.", "Lower under control."],
        ["Angle too steep"], ["Warm shoulders first."], ["db_bench_press", "incline_pushup"]),
    _ex("bb_bench_press", "Barbell Bench Press", "chest", ["triceps", "shoulders"], "advanced", "full_gym", False, 4, "5-8", 120,
        ["Grip slightly wider than shoulders.", "Lower to mid-chest.", "Drive through the floor and press up."],
        ["Bar bouncing", "Elbows flaring"], ["Always bench with a spotter or safety pins."], ["db_bench_press"]),
    _ex("cable_fly", "Cable Chest Fly", "chest", [], "intermediate", "full_gym", False, 3, "10-15", 60,
        ["Stand center of cable machine.", "Arms slightly bent, sweep hands together in front.", "Return under control."],
        ["Straight arms", "Shrugging shoulders"], ["Keep a soft bend in the elbows."], ["db_bench_press"]),

    # ---- BACK (8) ----
    _ex("inverted_row", "Inverted Row", "back", ["biceps"], "beginner", "none", True, 3, "8-12", 75,
        ["Lie under a bar or sturdy table.", "Pull chest to the bar.", "Lower with control."],
        ["Hips sagging", "Partial range"], ["Ensure surface is stable."], ["band_row", "db_row"]),
    _ex("band_row", "Band Seated Row", "back", ["biceps"], "beginner", "bands", True, 3, "12-15", 45,
        ["Seated, feet against a wall, band around soles.", "Pull elbows back, squeeze shoulder blades.", "Return under control."],
        ["Rounding the low back"], ["Anchor the band firmly."], ["inverted_row", "db_row"]),
    _ex("superman", "Superman Hold", "back", [], "beginner", "none", True, 3, "20-40s", 45,
        ["Lie face down.", "Lift chest and legs off the floor.", "Hold, then relax."],
        ["Cranking the neck up"], ["Keep gaze at the floor."], ["reverse_fly_band"]),
    _ex("db_row", "One-Arm Dumbbell Row", "back", ["biceps"], "intermediate", "dumbbells", True, 3, "8-12", 60,
        ["Knee and hand on a bench.", "Row dumbbell to hip.", "Lower under control."],
        ["Twisting the torso", "Yanking with the arm"], ["Keep a neutral spine."], ["inverted_row", "band_row"]),
    _ex("lat_pulldown", "Lat Pulldown", "back", ["biceps"], "intermediate", "full_gym", False, 3, "10-12", 75,
        ["Grip bar wider than shoulders.", "Pull bar to upper chest.", "Return slowly."],
        ["Leaning too far back", "Pulling behind the neck"], ["Keep chest up."], ["pullup"]),
    _ex("pullup", "Pull-up", "back", ["biceps"], "advanced", "home_gym", True, 3, "5-10", 120,
        ["Hang from a bar, hands overhand.", "Pull chin over the bar.", "Lower fully."],
        ["Kipping unintentionally"], ["Use a band or chair if needed."], ["lat_pulldown", "inverted_row"]),
    _ex("bb_deadlift", "Barbell Deadlift", "back", ["legs", "forearms"], "advanced", "full_gym", False, 4, "3-6", 150,
        ["Bar over mid-foot.", "Hinge, grip the bar.", "Drive floor away, stand tall.", "Lower with control."],
        ["Rounded lower back", "Bar drifting away"], ["Reset each rep. Do not ego-load."], ["db_row"]),
    _ex("reverse_fly_band", "Band Reverse Fly", "back", ["shoulders"], "beginner", "bands", True, 3, "12-15", 45,
        ["Hold band with both hands at chest height.", "Pull hands apart, squeezing shoulder blades.", "Return slowly."],
        ["Shrugging", "Using momentum"], ["Choose a band that lets you finish clean reps."], ["superman"]),

    # ---- SHOULDERS (6) ----
    _ex("pike_pushup", "Pike Push-up", "shoulders", ["triceps"], "intermediate", "none", True, 3, "6-10", 75,
        ["Downward-dog position, hips high.", "Lower crown of head toward the floor.", "Press back up."],
        ["Feet too close", "Elbows flaring"], ["Skip if wrists hurt."], ["db_shoulder_press"]),
    _ex("db_shoulder_press", "Dumbbell Shoulder Press", "shoulders", ["triceps"], "intermediate", "dumbbells", True, 3, "8-12", 75,
        ["Sit or stand with dumbbells at shoulders.", "Press overhead until arms extend.", "Lower to ear level."],
        ["Over-arching the back"], ["Brace the core."], ["pike_pushup"]),
    _ex("db_lateral_raise", "Dumbbell Lateral Raise", "shoulders", [], "beginner", "dumbbells", True, 3, "12-15", 45,
        ["Stand with dumbbells at sides.", "Raise arms to shoulder height with a slight bend.", "Lower slowly."],
        ["Swinging", "Going above shoulder height"], ["Keep shoulders down."], ["band_lateral_raise"]),
    _ex("band_lateral_raise", "Band Lateral Raise", "shoulders", [], "beginner", "bands", True, 3, "12-15", 45,
        ["Stand on the band.", "Raise arms out to shoulder height.", "Lower with control."],
        ["Shrugging"], ["Choose a band you can control."], ["db_lateral_raise"]),
    _ex("bb_overhead_press", "Barbell Overhead Press", "shoulders", ["triceps"], "advanced", "full_gym", False, 4, "5-8", 120,
        ["Bar at collarbones.", "Press overhead, head through the window.", "Lower to shoulders."],
        ["Pressing behind the neck", "Losing bracing"], ["Warm shoulders. Do not press past a shoulder tweak."], ["db_shoulder_press"]),
    _ex("face_pull", "Face Pull", "shoulders", ["back"], "intermediate", "full_gym", False, 3, "12-15", 60,
        ["Rope at eye height.", "Pull rope to face, elbows high.", "Return under control."],
        ["Using too much weight"], ["Great for shoulder health — do these often."], ["reverse_fly_band"]),

    # ---- BICEPS (5) ----
    _ex("chin_up", "Chin-up", "biceps", ["back"], "advanced", "home_gym", True, 3, "5-10", 120,
        ["Hang with palms facing you.", "Pull chin over the bar.", "Lower fully."],
        ["Half reps"], ["Use a band assist as needed."], ["db_curl"]),
    _ex("db_curl", "Dumbbell Curl", "biceps", ["forearms"], "beginner", "dumbbells", True, 3, "10-12", 45,
        ["Stand tall, dumbbells at sides.", "Curl toward shoulders without swinging.", "Lower fully."],
        ["Swinging body", "Half-reps"], ["Keep elbows pinned."], ["band_curl"]),
    _ex("db_hammer_curl", "Hammer Curl", "biceps", ["forearms"], "beginner", "dumbbells", True, 3, "10-12", 45,
        ["Palms face each other.", "Curl dumbbells to shoulders.", "Lower under control."],
        ["Rocking the body"], ["Keep wrists neutral."], ["db_curl"]),
    _ex("band_curl", "Band Curl", "biceps", [], "beginner", "bands", True, 3, "12-15", 45,
        ["Stand on band.", "Curl handles to shoulders.", "Lower slowly."],
        ["Losing tension at the bottom"], ["Anchor firmly under both feet."], ["db_curl"]),
    _ex("bb_curl", "Barbell Curl", "biceps", ["forearms"], "intermediate", "full_gym", False, 3, "8-12", 60,
        ["Bar in front of you, shoulder-width grip.", "Curl to shoulders.", "Lower fully."],
        ["Swinging body"], ["Do not hyperextend at the top."], ["db_curl"]),

    # ---- TRICEPS (5) ----
    _ex("tricep_dip_bench", "Bench Tricep Dip", "triceps", ["shoulders"], "beginner", "none", True, 3, "8-12", 60,
        ["Sit on a bench, hands beside hips.", "Slide off, lower until elbows hit 90°.", "Press back up."],
        ["Shoulders shrugging", "Dipping too deep"], ["Stop if front shoulders pinch."], ["diamond_pushup"]),
    _ex("diamond_pushup", "Diamond Push-up", "triceps", ["chest"], "intermediate", "none", True, 3, "6-10", 60,
        ["Hands form a diamond.", "Lower chest to hands.", "Press back up."],
        ["Elbows flaring wide", "Sagging hips"], ["Regress to knees if needed."], ["tricep_dip_bench"]),
    _ex("db_tricep_kickback", "Dumbbell Kickback", "triceps", [], "beginner", "dumbbells", True, 3, "10-12", 45,
        ["Hinge forward, upper arm parallel to floor.", "Extend the elbow back.", "Return under control."],
        ["Moving the upper arm"], ["Keep elbow pinned."], ["band_pushdown"]),
    _ex("db_overhead_extension", "Overhead Tricep Extension", "triceps", [], "intermediate", "dumbbells", True, 3, "8-12", 60,
        ["Hold one dumbbell overhead with both hands.", "Lower behind the head.", "Press back up."],
        ["Elbows flaring"], ["Warm the shoulders first."], ["db_tricep_kickback"]),
    _ex("band_pushdown", "Band Tricep Pushdown", "triceps", [], "beginner", "bands", True, 3, "12-15", 45,
        ["Anchor band overhead.", "Push handles down until arms extend.", "Return slowly."],
        ["Elbows drifting forward"], ["Keep elbows tucked."], ["db_tricep_kickback"]),

    # ---- LEGS (10) ----
    _ex("bodyweight_squat", "Bodyweight Squat", "legs", ["abs"], "beginner", "none", True, 3, "12-20", 60,
        ["Feet shoulder-width, toes slightly out.", "Sit hips back and down.", "Drive through the floor to stand."],
        ["Knees caving in", "Heels lifting"], ["Move only in a pain-free range."], ["goblet_squat", "wall_squat"]),
    _ex("wall_squat", "Wall Sit", "legs", [], "beginner", "none", True, 3, "20-45s", 45,
        ["Back against wall, thighs parallel to floor.", "Hold the position.", "Breathe steadily."],
        ["Sliding down under 90°"], ["Come out if knees hurt."], ["bodyweight_squat"]),
    _ex("reverse_lunge", "Reverse Lunge", "legs", ["abs"], "beginner", "none", True, 3, "8/leg", 60,
        ["Step back, lower until both knees are ~90°.", "Drive through the front heel to return."],
        ["Front knee caving", "Torso collapsing"], ["Use a wall for balance if needed."], ["bodyweight_squat"]),
    _ex("goblet_squat", "Goblet Squat", "legs", [], "beginner", "dumbbells", True, 3, "8-12", 75,
        ["Hold a dumbbell at the chest.", "Squat to depth.", "Stand up."],
        ["Rounding the low back"], ["Choose a weight you can control."], ["bodyweight_squat"]),
    _ex("db_rdl", "Dumbbell Romanian Deadlift", "legs", ["back"], "intermediate", "dumbbells", True, 3, "8-12", 90,
        ["Dumbbells in front of thighs.", "Hinge at hips, slight knee bend.", "Return standing."],
        ["Squatting instead of hinging", "Bar drifting forward"], ["Keep spine long."], ["bb_deadlift"]),
    _ex("bulgarian_split_squat", "Bulgarian Split Squat", "legs", ["abs"], "intermediate", "dumbbells", True, 3, "6-10/leg", 90,
        ["Rear foot on a bench.", "Lower back knee toward the floor.", "Drive through the front heel."],
        ["Torso caving", "Front knee flaring out"], ["Master bodyweight first."], ["reverse_lunge"]),
    _ex("bb_back_squat", "Barbell Back Squat", "legs", ["abs"], "advanced", "full_gym", False, 4, "5-8", 150,
        ["Bar on upper back.", "Squat to depth.", "Drive through mid-foot."],
        ["Butt-wink", "Knees caving"], ["Use safety bars; do not ego-load."], ["goblet_squat"]),
    _ex("leg_press", "Leg Press", "legs", [], "intermediate", "full_gym", False, 3, "10-12", 90,
        ["Feet shoulder-width on the platform.", "Lower until knees track over toes.", "Press back."],
        ["Locking knees hard", "Going too deep and lifting hips"], ["Do not remove safety catches."], ["goblet_squat"]),
    _ex("glute_bridge", "Glute Bridge", "legs", [], "beginner", "none", True, 3, "12-15", 45,
        ["Lie on your back, knees bent.", "Drive hips up, squeeze glutes.", "Lower slowly."],
        ["Over-arching the low back"], ["Ribs down, glutes doing the work."], ["hip_thrust"]),
    _ex("hip_thrust", "Barbell Hip Thrust", "legs", [], "intermediate", "full_gym", False, 3, "8-12", 90,
        ["Upper back on a bench, barbell on hips.", "Drive hips up.", "Lower under control."],
        ["Over-extending at the top"], ["Use a pad on the bar."], ["glute_bridge"]),

    # ---- ABS (7) ----
    _ex("plank", "Plank", "abs", ["shoulders"], "beginner", "none", True, 3, "20-45s", 45,
        ["Forearms and toes, straight line head to heels.", "Squeeze glutes and abs.", "Breathe."],
        ["Hips sagging or piking"], ["Come down if the low back hurts."], ["side_plank", "dead_bug"]),
    _ex("side_plank", "Side Plank", "abs", [], "intermediate", "none", True, 3, "20-40s/side", 45,
        ["On one elbow, stack the hips.", "Lift hips off the floor.", "Hold."],
        ["Hips sagging"], ["Regress to knees if needed."], ["plank"]),
    _ex("dead_bug", "Dead Bug", "abs", [], "beginner", "none", True, 3, "8-10/side", 45,
        ["On your back, arms up, knees over hips.", "Slowly extend opposite arm and leg.", "Return."],
        ["Low back peeling off the floor"], ["Move slowly."], ["plank"]),
    _ex("bicycle_crunch", "Bicycle Crunch", "abs", [], "beginner", "none", True, 3, "10-15/side", 45,
        ["On your back, hands behind head.", "Rotate opposite elbow to knee.", "Alternate."],
        ["Yanking the neck"], ["Keep the low back in contact."], ["dead_bug"]),
    _ex("hanging_knee_raise", "Hanging Knee Raise", "abs", [], "intermediate", "home_gym", True, 3, "8-12", 60,
        ["Hang from a bar.", "Raise knees toward chest.", "Lower under control."],
        ["Swinging"], ["Come down if the shoulders overload."], ["dead_bug"]),
    _ex("cable_crunch", "Cable Crunch", "abs", [], "intermediate", "full_gym", False, 3, "12-15", 60,
        ["Kneel, rope behind the head.", "Crunch down using the abs.", "Return under control."],
        ["Pulling with the arms"], ["Move in a smooth range."], ["plank"]),
    _ex("mountain_climber", "Mountain Climber", "abs", ["legs"], "beginner", "none", True, 3, "20-30s", 45,
        ["Plank position.", "Drive knees toward chest alternately.", "Steady pace."],
        ["Hips bouncing"], ["Keep the pace controlled."], ["plank"]),

    # ---- CALVES (4) ----
    _ex("standing_calf_raise", "Standing Calf Raise", "calves", [], "beginner", "none", True, 3, "15-20", 45,
        ["Stand tall.", "Rise onto the balls of the feet.", "Lower with control."],
        ["Bouncing"], ["Do not roll ankles outward."], ["seated_calf_raise"]),
    _ex("seated_calf_raise", "Seated Calf Raise", "calves", [], "beginner", "dumbbells", True, 3, "15-20", 45,
        ["Seated, dumbbells on knees.", "Rise onto the balls of the feet.", "Lower slowly."],
        ["Rushing"], ["Keep the movement smooth."], ["standing_calf_raise"]),
    _ex("single_leg_calf_raise", "Single-Leg Calf Raise", "calves", [], "intermediate", "none", True, 3, "10-15/leg", 60,
        ["Stand on one foot, hold a wall for balance.", "Rise onto the ball of the foot.", "Lower under control."],
        ["Rushing"], ["Use a step for full range."], ["standing_calf_raise"]),
    _ex("machine_calf_raise", "Machine Calf Raise", "calves", [], "intermediate", "full_gym", False, 4, "12-15", 60,
        ["Shoulders under the pads.", "Rise onto balls of the feet.", "Lower under control."],
        ["Cutting range short"], ["Full range beats heavy loads."], ["seated_calf_raise"]),

    # ---- FOREARMS (3) ----
    _ex("dead_hang", "Dead Hang", "forearms", ["back"], "beginner", "home_gym", True, 3, "20-40s", 60,
        ["Hang from a bar with a firm grip.", "Keep shoulders active.", "Breathe."],
        ["Shoulders shrugging up"], ["Come down before the grip fails."], ["farmers_carry"]),
    _ex("farmers_carry", "Farmer's Carry", "forearms", ["abs", "back"], "beginner", "dumbbells", True, 3, "30-45s", 60,
        ["Heavy dumbbells at sides.", "Stand tall, walk steadily.", "Keep the spine long."],
        ["Slouching", "Dropping shoulders"], ["Choose a weight you can control."], ["dead_hang"]),
    _ex("wrist_curl", "Dumbbell Wrist Curl", "forearms", [], "beginner", "dumbbells", True, 3, "12-15", 45,
        ["Forearms on knees, palms up.", "Curl wrists up.", "Lower slowly."],
        ["Using the arms"], ["Stay in a comfortable range."], ["dead_hang"]),

    # ---- FULL BODY / CONDITIONING (4) ----
    _ex("burpee", "Burpee", "full_body", ["chest", "legs"], "intermediate", "none", True, 3, "8-12", 60,
        ["Squat, hands on floor.", "Jump feet back to plank, do a push-up.", "Jump feet in and stand tall."],
        ["Sagging hips in the plank"], ["Regress to step-outs if needed."], ["mountain_climber"]),
    _ex("jumping_jack", "Jumping Jacks", "full_body", ["calves"], "beginner", "none", True, 3, "30-45s", 30,
        ["Jump feet out while arms overhead.", "Return in rhythm."],
        ["Landing hard"], ["Great warm-up choice."], ["mountain_climber"]),
    _ex("db_thruster", "Dumbbell Thruster", "full_body", ["shoulders", "legs"], "advanced", "dumbbells", True, 3, "8-10", 90,
        ["Dumbbells on shoulders.", "Squat, then press overhead as you stand.", "Return."],
        ["Pressing before extending"], ["Master goblet squat + press first."], ["burpee"]),
    _ex("kb_swing", "Dumbbell Swing", "full_body", ["back", "legs"], "intermediate", "dumbbells", True, 3, "12-15", 75,
        ["Hinge, swing dumbbell between the legs.", "Snap hips to swing to chest height."],
        ["Squatting instead of hinging"], ["Keep spine long."], ["db_rdl"]),
]

# Simple in-memory lookup.
EXERCISE_BY_ID: Dict[str, Dict[str, Any]] = {e["id"]: e for e in EXERCISES}


# ---------------------------------------------------------------------------
# Splits
# ---------------------------------------------------------------------------
SPLITS: List[Dict[str, Any]] = [
    {
        "id": "full_body", "label": "Full Body",
        "description": "3 sessions per week hitting every major muscle group.",
        "days_per_week": 3,
        "rotation": [
            ["chest", "back", "legs", "shoulders", "abs"],
            ["chest", "back", "legs", "biceps", "triceps"],
            ["legs", "chest", "back", "shoulders", "abs"],
        ],
    },
    {
        "id": "one_per_day", "label": "1 Muscle Per Day",
        "description": "5 focused sessions, one muscle group each day.",
        "days_per_week": 5,
        "rotation": [["chest"], ["back"], ["legs"], ["shoulders"], ["biceps", "triceps"]],
    },
    {
        "id": "two_per_day", "label": "2 Muscles Per Day",
        "description": "4 balanced sessions pairing complementary muscles.",
        "days_per_week": 4,
        "rotation": [
            ["chest", "triceps"],
            ["back", "biceps"],
            ["legs", "calves"],
            ["shoulders", "abs"],
        ],
    },
    {
        "id": "ppl", "label": "Push · Pull · Legs",
        "description": "6-day push / pull / legs rotation.",
        "days_per_week": 6,
        "rotation": [
            ["chest", "shoulders", "triceps"],
            ["back", "biceps", "forearms"],
            ["legs", "calves", "abs"],
            ["chest", "shoulders", "triceps"],
            ["back", "biceps", "forearms"],
            ["legs", "calves", "abs"],
        ],
    },
    {
        "id": "ai_recommended", "label": "AI Recommended",
        "description": "Forge AI picks the muscles based on your goal, recovery, and history.",
        "days_per_week": 4,
        "rotation": None,  # computed dynamically
    },
]
SPLIT_BY_ID: Dict[str, Dict[str, Any]] = {s["id"]: s for s in SPLITS}


# ---------------------------------------------------------------------------
# Recovery + progression
# ---------------------------------------------------------------------------
def recovery_snapshot(
    recent_workouts: List[Dict[str, Any]], now: Optional[datetime] = None
) -> Dict[str, Dict[str, Any]]:
    """For each muscle, when is it ready to train again?

    Uses fixed baseline hours + a bump per point of soreness above 1.
    """
    now = now or datetime.now(timezone.utc)
    latest: Dict[str, Tuple[datetime, int]] = {}
    for w in recent_workouts:
        completed_at = w.get("completed_at")
        if not completed_at:
            continue
        if isinstance(completed_at, str):
            completed_at = datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
        if completed_at.tzinfo is None:
            completed_at = completed_at.replace(tzinfo=timezone.utc)
        soreness = w.get("soreness_report") or {}
        for m in (w.get("muscles_trained") or []):
            prev = latest.get(m)
            if not prev or completed_at > prev[0]:
                latest[m] = (completed_at, int(soreness.get(m, 0) or 0))

    result: Dict[str, Dict[str, Any]] = {}
    for muscle in MUSCLES:
        if muscle == "full_body":
            continue
        base_hours = RECOVERY_HOURS.get(muscle, 48)
        if muscle in latest:
            completed_at, soreness = latest[muscle]
            hours = base_hours + max(0, soreness - 1) * HOURS_PER_SORENESS_POINT
            ready_at = completed_at + timedelta(hours=hours)
            hours_remaining = max(0.0, (ready_at - now).total_seconds() / 3600.0)
            result[muscle] = {
                "last_trained_at": completed_at.isoformat(),
                "ready_at": ready_at.isoformat(),
                "hours_remaining": round(hours_remaining, 1),
                "ready": hours_remaining <= 0.5,
                "reported_soreness": soreness,
            }
        else:
            result[muscle] = {
                "last_trained_at": None,
                "ready_at": now.isoformat(),
                "hours_remaining": 0.0,
                "ready": True,
                "reported_soreness": 0,
            }
    return result


def progression_target(prior_logs: List[Dict[str, Any]], base_sets: int, base_reps: str) -> Dict[str, Any]:
    """Auto-bump rule:
       * Every set at or above the top of the rep range → +1 rep next time.
       * Top of range + 3 reached on all sets → add a set instead, reset reps to the range top.
    """
    result = {"sets": base_sets, "reps": base_reps, "note": "starting weight"}
    if not prior_logs:
        return result
    last = prior_logs[-1]
    top_reps = _range_top(base_reps)
    if top_reps is None:  # timed exercise ("20-40s") — keep as is
        return result
    sets_logged: List[int] = [int(s.get("reps") or 0) for s in (last.get("sets") or [])]
    if not sets_logged or any(r < top_reps for r in sets_logged):
        return result
    if all(r >= top_reps + 3 for r in sets_logged):
        return {"sets": base_sets + 1, "reps": base_reps, "note": "add a set"}
    new_top = top_reps + 1
    bottom = _range_bottom(base_reps) or new_top
    return {"sets": base_sets, "reps": f"{bottom}-{new_top}", "note": "add a rep"}


def _range_top(reps: str) -> Optional[int]:
    try:
        head = reps.split("/")[0].split("s")[0]
        parts = head.split("-")
        return int(parts[-1])
    except Exception:  # pragma: no cover
        return None


def _range_bottom(reps: str) -> Optional[int]:
    try:
        head = reps.split("/")[0].split("s")[0]
        parts = head.split("-")
        return int(parts[0])
    except Exception:  # pragma: no cover
        return None


# ---------------------------------------------------------------------------
# Workout generation
# ---------------------------------------------------------------------------
@dataclass
class GenerationInput:
    user_id: str
    goal: str
    experience: str
    equipment: str  # tier ID
    target_minutes: int
    split_id: str
    day_index: int  # 0-based within the rotation
    recent_workouts: List[Dict[str, Any]]  # newest first
    prior_logs_by_exercise: Dict[str, List[Dict[str, Any]]]


def pick_muscles_for_ai(inp: GenerationInput) -> List[str]:
    """AI Recommended split: prefer muscles that are ready and match the goal."""
    goal_bias = {
        "Fat Loss":       ["full_body", "legs", "back", "chest"],
        "Weight Gain":    ["chest", "back", "legs", "shoulders"],
        "Muscle Gain":    ["chest", "back", "legs", "shoulders"],
        "General Fitness":["full_body", "legs", "back", "chest", "abs"],
        "Running":        ["legs", "calves", "abs", "back"],
        "Martial Arts":   ["full_body", "legs", "abs", "shoulders"],
    }.get(inp.goal, ["chest", "back", "legs"])
    ready = recovery_snapshot(inp.recent_workouts)
    ready_muscles = [m for m in goal_bias if ready.get(m, {}).get("ready", True)]
    picked = ready_muscles[:2] if ready_muscles else goal_bias[:2]
    return picked or ["full_body"]


def _seeded_rng(user_id: str, day_index: int, split_id: str) -> random.Random:
    seed = int(hashlib.md5(f"{user_id}:{split_id}:{day_index}".encode()).hexdigest()[:8], 16)
    return random.Random(seed)


def _difficulty_allowed(experience: str) -> List[str]:
    if experience == "Beginner":
        return ["beginner"]
    if experience == "Intermediate":
        return ["beginner", "intermediate"]
    return ["beginner", "intermediate", "advanced"]


def _pick_exercises_for_muscle(
    muscle: str, allowed_equipment: List[str], allowed_difficulty: List[str],
    limit: int, rng: random.Random,
) -> List[Dict[str, Any]]:
    pool = [
        e for e in EXERCISES
        if (e["target_muscle"] == muscle or muscle in e.get("secondary_muscles", []))
        and e["equipment"] in allowed_equipment
        and e["difficulty"] in allowed_difficulty
    ]
    # Prefer primary-target exercises first.
    primary = [e for e in pool if e["target_muscle"] == muscle]
    secondary = [e for e in pool if e["target_muscle"] != muscle]
    rng.shuffle(primary)
    rng.shuffle(secondary)
    picks: List[Dict[str, Any]] = []
    for e in primary + secondary:
        if e["id"] in {p["id"] for p in picks}:
            continue
        picks.append(e)
        if len(picks) >= limit:
            break
    return picks


def generate_workout(inp: GenerationInput) -> Dict[str, Any]:
    """Build today's workout plan. Returns a dict ready to be persisted."""
    split = SPLIT_BY_ID.get(inp.split_id)
    if not split:
        raise ValueError(f"Unknown split '{inp.split_id}'")
    if split["id"] == "ai_recommended":
        muscles_today = pick_muscles_for_ai(inp)
    else:
        rotation = split["rotation"]
        muscles_today = list(rotation[inp.day_index % len(rotation)])

    # Filter out muscles that are still recovering unless everything is red.
    ready = recovery_snapshot(inp.recent_workouts)
    ready_today = [m for m in muscles_today if ready.get(m, {}).get("ready", True)]
    if not ready_today:  # extreme case — respect user's split anyway with a lighter volume
        ready_today = muscles_today
        volume_note = "All targeted muscles are still recovering — session downscaled."
        volume_multiplier = 0.7
    else:
        volume_note = None
        volume_multiplier = 1.0

    allowed_equipment = EQUIPMENT_HIERARCHY.get(inp.equipment, ["none"])
    allowed_difficulty = _difficulty_allowed(inp.experience)
    rng = _seeded_rng(inp.user_id, inp.day_index, inp.split_id)

    # Time budgeting: assume ~7 minutes per exercise (sets + rest).
    minutes_per_exercise = 7
    max_exercises = max(3, inp.target_minutes // minutes_per_exercise)

    per_muscle_cap = max(2, min(4, max_exercises // max(1, len(ready_today))))
    exercises_out: List[Dict[str, Any]] = []
    for muscle in ready_today:
        picks = _pick_exercises_for_muscle(
            muscle, allowed_equipment, allowed_difficulty, per_muscle_cap, rng
        )
        for ex in picks:
            prior_logs = inp.prior_logs_by_exercise.get(ex["id"], [])
            progression = progression_target(prior_logs, ex["sets"], ex["reps"])
            sets = max(1, int(round(progression["sets"] * volume_multiplier)))
            exercises_out.append({
                "exercise_id": ex["id"],
                "name": ex["name"],
                "target_muscle": ex["target_muscle"],
                "secondary_muscles": ex["secondary_muscles"],
                "difficulty": ex["difficulty"],
                "equipment": ex["equipment"],
                "sets": sets,
                "reps": progression["reps"],
                "rest_seconds": ex["rest_seconds"],
                "instructions": ex["instructions"],
                "common_mistakes": ex["common_mistakes"],
                "safety_notes": ex["safety_notes"],
                "alternatives": ex["alternatives"],
                "progression_note": progression["note"],
            })
    exercises_out = exercises_out[:max_exercises]

    return {
        "split_id": inp.split_id,
        "split_label": split["label"],
        "day_index": inp.day_index,
        "muscles_planned": ready_today,
        "muscles_requested": muscles_today,
        "exercises": exercises_out,
        "target_minutes": inp.target_minutes,
        "equipment": inp.equipment,
        "goal": inp.goal,
        "experience": inp.experience,
        "volume_note": volume_note,
    }


def fitness_snapshot_for_ai(
    user_id: str, recent_workouts: List[Dict[str, Any]],
    latest_assessment: Optional[Dict[str, Any]] = None,
    active_split_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Bundle read-only fitness data for the Forge AI context."""
    recent = []
    for w in recent_workouts[:3]:
        recent.append({
            "date": (w.get("completed_at") or w.get("created_at")).isoformat()
                    if isinstance(w.get("completed_at") or w.get("created_at"), datetime)
                    else (w.get("completed_at") or w.get("created_at")),
            "muscles": w.get("muscles_trained") or [],
            "exercises_completed": [e.get("exercise_id") for e in (w.get("exercises_completed") or [])],
            "duration_seconds": w.get("duration_seconds"),
        })
    return {
        "active_split": active_split_id,
        "recent_workouts": recent,
        "recovery": recovery_snapshot(recent_workouts),
        "latest_assessment": latest_assessment,
    }
