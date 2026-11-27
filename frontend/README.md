# NEXUS — Supply Chain Intelligence (frontend)

*Disruption Response & Decision Platform.* This is the React and TypeScript frontend for the Supply Chain Disruption Response Agent (BRD v1.3). It is a separate app in `frontend/`. The FastAPI backend in `backend/` is the single source of truth for workflow state, feasibility, ranking, approvals and evidence.

## Run locally

```
# backend (from backend/)
python cli.py seed-db
python cli.py ingest
uvicorn main:app --port 8000

# frontend (from frontend/)
npm install
npm run dev        # http://localhost:5173 (the /api proxy forwards to http://localhost:8000)
```

Set `NEXUS_BACKEND_URL` to point the dev proxy at a different backend. The frontend never handles API keys.

## Scripts

| Command | Purpose |
|---|---|
| `npm run dev` | Vite dev server with the API proxy |
| `npm run build` | type-check and production build |
| `npm run typecheck` | TypeScript only |
| `npm test` | Vitest and React Testing Library |

## Structure

```
src/
  api/          client.ts (X-User-Id, error normalisation), endpoints.ts (one function per backend endpoint), types.ts
  auth/         IdentityProvider (demo identity), permissions (mirrors the backend role matrix), guards
  app/          App (providers, routes), navigation registry, shared hooks
  components/   ui/ (design-system primitives), layout/ (shell, sidebar, header, page header, logo)
  features/     identity/ (entry page), overview/ (role dashboards), cases/ (register, report a disruption, Notice Reader),
                workspace/ (case workspace, decisions, Recovery Advisor), approvals/, evidence/, knowledge/ (library, approvals),
                ask/, activity/, system/ (health, users, settings, history), explore/, shared/
  styles/       tokens.css (design tokens), base.css
  test/         fetch-level backend fake for component tests
```

## Identity

The identity screen lists the active seeded users from `GET /identities` and verifies the selection with `GET /me`.

- **This is demonstration identification, not authentication** (decision A9). Anyone using the environment can select any identity.
- The backend validates the identity and its role on every request.
- The frontend only hides what a role cannot use; the backend enforces every permission.
