# BodyForge Mobile PRD

## Problem statement
Build a premium AI-powered fitness mobile foundation for BodyForge, with Forge AI branding, authentication, onboarding, core navigation, and scalable future modules.

## Architecture
- Expo React Native mobile client with Expo Router entry, MaterialCommunityIcons, SecureStore session persistence, and a dark-first design system.
- FastAPI backend using MongoDB, bearer sessions, email/password auth, Emergent-managed Google OAuth exchange, and profile/dashboard APIs.
- API calls use the configured `EXPO_PUBLIC_BACKEND_URL` and `/api` prefix.

## User personas
- New fitness users who need guided onboarding and clear starting points.
- Experienced athletes who want a fast command center for training categories.
- Future Forge AI users seeking personalized fitness guidance.

## Core requirements
- Google and email authentication with forgot-password entry point.
- Profile onboarding: name, age, height, weight, country, goal, experience, diet.
- Bottom navigation: Home, Fitness, Martial Arts, AI Coach, Profile.
- Home cards for Fitness, Nutrition, Running, Martial Arts, Recovery, and AI Coach.
- Profile, Settings, Progress, Notifications foundation screens.
- Premium dark-first styling with light-mode preference control.

## Implemented (2026-02-20)
- Added secure email registration/login sessions and Google OAuth session exchange endpoints.
- Added onboarding profile persistence and authenticated dashboard/me APIs.
- Built BodyForge auth, onboarding wizard, five-tab shell, home dashboard, feature foundations, profile, settings, progress, and notifications screens.
- Preserved icon font prewarming in the root layout.

## Prioritized backlog
- P0: Add automated password-reset delivery and production OAuth redirect validation.
- P1: Add real workout logging, progress charts, reminders, and nutrition data.
- P1: Connect Forge AI chat and personalized plan generation.
- P2: Add offline cache, localization, richer motion, and native push notifications.

## Next tasks
1. Validate OAuth on iOS and Android builds.
2. Implement workout and progress data models.
3. Add Forge AI provider integration after product prompts are finalized.