# BodyForge — Product Requirements

## What we're building
BodyForge is a mobile-first, dark-first fitness app. Users sign up, complete a short profile, and land on a 5-tab command center. Forge AI is the in-app coach powered by OpenAI GPT-5.4 Mini via the Emergent Universal LLM Key. Step 3 turns the Fitness tab into a real training engine.

## Users
Everyday athletes across all levels (beginner → advanced) and goals (fat loss, muscle gain, running, martial arts, general fitness).

## Step 1 — Foundation (shipped)
- Email + Google auth, forgot-password stub
- Onboarding: name / age / height / weight / country / goal / experience / diet
- 5-tab nav: Home · Fitness · Martial Arts · Forge AI · Profile
- Home command center with 6 module cards
- Profile · Settings (light/dark) · Progress · Notifications
- Backend: FastAPI + MongoDB. All routes prefixed `/api`.

## Step 2 — Forge AI Foundation (shipped)
- Chat UI on the Forge AI tab (dark-first). Empty state with tap-and-go prompts, tier badge, message bubbles, typing indicator, error + retry, new conversation, history sheet with delete.
- `POST /api/ai/chat` (JWT). Persists user + assistant messages. Creates a conversation on the first turn.
- Server-side context injection: profile, subscription tier, memory (preferences · goals · takeaways).
- Strict system prompt (coach persona, no medical diagnosis, safety-first).
- Mock action schemas surfaced via `/api/ai/config`.
- Subscription tiers: free (default) / premium / pro with capability lists.
- Long-term memory refreshed every 5 user messages in the background.

## Step 3 — Fitness Engine (this iteration)
- Curated exercise catalog: 60 movements across 10 muscle groups and 5 equipment tiers (none / bands / dumbbells / home_gym / full_gym). Each exercise ships with target + secondary muscles, difficulty, sets, reps, rest, instructions, common mistakes, safety notes, alternatives.
- 5 split types: Full Body, 1 Muscle Per Day, 2 Muscles Per Day, Push · Pull · Legs, AI Recommended (Forge AI picks muscles from your goal + recovery).
- Muscle recovery model: fixed baseline hours per muscle (Chest 48h, Legs 72h, Abs 24h, etc.) + soreness self-report (0-5 points, each point above 1 adds 6h).
- Auto-progression: bump reps to the top of the range, then add a set when the top+3 is hit — session over session.
- Workout generator considers profile, goal, experience level (difficulty gating), available equipment, target time, split rotation, muscle readiness, and prior logs.
- Workout runner: exercise-by-exercise flow with sets/reps logging and a background-safe rest timer (expo-notifications local scheduled notification).
- Workout history + completion recap.
- Assessments: baseline + Month 1 / Month 3 / Month 6 / Year 1 (push-ups, squats, plank, 1 km run, weight, measurements).
- Progress compare: baseline vs latest deltas + consistency over the last 4 weeks.
- Forge AI ↔ Fitness: read-only fitness snapshot (recent workouts, active split, recovery, latest assessment) now flows into the coach's context so it can reference actual training data.

## API surface (Step 3 additions)
- `GET  /api/fitness/catalog`
- `POST /api/fitness/workouts/generate`
- `POST /api/fitness/workouts/{id}/start`
- `POST /api/fitness/workouts/{id}/complete`
- `GET  /api/fitness/workouts`
- `GET  /api/fitness/workouts/{id}`
- `GET  /api/fitness/recovery`
- `POST /api/fitness/assessments`
- `GET  /api/fitness/assessments`
- `GET  /api/fitness/progress`

## Non-goals (deferred)
- Executing AI actions on Fitness data (create_workout_plan, modify_workout_plan) — schemas exist, mutation wiring is next
- Nutrition, Running GPS, Martial Arts Academy, Community, Payments, Body Scan, Form Analysis
- Streaming AI responses (interfaces are ready, transport not switched)

## Tech
Expo React Native · FastAPI · MongoDB · emergentintegrations (Emergent Universal LLM Key). Model: `openai/gpt-5.4-mini`. Local scheduled notifications via `expo-notifications`.

## Verification
- Backend: 10/10 pytest passed (catalog exact-match, generator gating, workout lifecycle, recovery math, isolation, assessment/progress).
- Frontend: complete Fitness happy path passed on preview after fixing a tap-through bug on the preview/assessment screens.
