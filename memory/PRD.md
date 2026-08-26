# BodyForge — Product Requirements

## What we're building
BodyForge is a mobile-first, dark-first fitness app. Users sign up, complete a short profile, and land on a 5-tab command center. Step 2 adds **Forge AI**, an in-app coach powered by OpenAI GPT-5.4 Mini via the Emergent Universal LLM Key.

## Users
Everyday athletes across all levels (beginner → advanced), across goals (fat loss, muscle gain, running, martial arts, general fitness).

## Step 1 — Foundation (shipped)
- Email + Google auth, forgot-password stub
- Onboarding: name / age / height / weight / country / goal / experience / diet
- 5-tab nav: Home · Fitness · Martial Arts · Forge AI · Profile
- Home command center with 6 module cards
- Profile · Settings (light/dark) · Progress · Notifications
- Backend: FastAPI + MongoDB. All routes prefixed `/api`.

## Step 2 — Forge AI Foundation (this iteration)
- Chat UI on the Forge AI tab (dark-first). Empty state with 4 tap-and-go prompts, Free tier badge, message bubbles, typing indicator, error + retry, new conversation, conversation history sheet with delete.
- Backend `POST /api/ai/chat` (JWT-authenticated). Persists user + assistant messages. Creates a conversation on the first turn; continues on the same `conversation_id` after.
- Server-side context injection: profile (goal, level, diet, stats), subscription tier, and learned memory (preferences · goals · takeaways).
- Strict system prompt (coach persona, no medical diagnosis, safety-first, no prompt exposure, no invented pricing).
- Mock action schemas surfaced via `/api/ai/config`: create_workout_plan, modify_workout_plan, create_meal_plan, log_workout, set_reminder. Execution is future work.
- Subscription tier awareness: free (default) / premium / pro with capability lists.
- Long-term memory refreshed as a background task every 5 user messages.
- Streaming-ready service interface (single-file swap to `stream_message` when we're ready to SSE).

## API surface (Step 2 additions)
- `GET  /api/ai/config`
- `GET  /api/ai/conversations`
- `POST /api/ai/conversations`
- `GET  /api/ai/conversations/{id}`
- `DEL  /api/ai/conversations/{id}`
- `POST /api/ai/chat`

## Non-goals (deferred)
- Real workout / nutrition / running / martial-arts engines
- Executing AI actions (currently schema-only)
- Streaming responses (interfaces are ready, transport not switched)
- Payments / subscription upgrade flow

## Tech
Expo React Native · FastAPI · MongoDB · `emergentintegrations` (Emergent Universal LLM Key). Model: `openai/gpt-5.4-mini`.

## Verification
- Backend: 17/17 pytest passed (live LLM call, all AI endpoints + Step 1 regression).
- Frontend: full chat send flow + history + delete + regression passed on preview.
