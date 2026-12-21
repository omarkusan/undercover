# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.
7. Each part reaches the backend and outside services through one client module of its own: the claim agent through `agent/tools.py`, the improver through `agent/improver_api.py`, the backend's calls to the agent's service through `backend/agent_service.py`, the judge through `backend/judge.py`, and the dashboard through `dashboard/src/api.ts`, with Supabase only through `dashboard/src/supabase.ts`.
8. An agent's instructions are written as goals: what it's for, what it works from and what it can't change. Data an agent follows, such as the improver's recipe, may be a list of steps.
