# Frontend Stage 2 report: design system, shell, identity, navigation, API client

Status: complete, awaiting review. Stage 3 (dashboard) has not been started.

## Delivered

- **Design system:**
  - `styles/tokens.css`: navy `#172C46` primary, warm white `#F7F8FA`, teal `#287F83` accent, restrained status colours, Inter (bundled locally), a 4-pt spacing grid, 4–6 px radii, borders rather than shadows, short motion that respects reduced-motion settings.
  - UI primitives in `components/ui`: Button, Badge (status pill), Panel, Skeleton, Spinner, EmptyState, ErrorState, Callout, TextField and SelectField, KeyValue, ToastProvider, Dialog and ConfirmDialog (focus trap, Escape, focus returned afterwards).
- **Application shell:** compact navy sidebar grouped into Operations, Knowledge and Governance, with an active marker, collapse toggle and approvals count. The top header shows the product context and current page, the manager's pending-action indicator, a "Demo identity" badge and the user menu (identity, role, user id, the non-authentication note, switch identity). It also has a page header component, a skip link and responsive behaviour: icon rail at 1100 px or less, drawer at 720 px or less.
- **Unified demo identity screen:** one screen for all roles. Identities are grouped by role with a role summary. A warning callout carries the backend notice ("Demonstration identification only. This is not authentication…"). A typed user id is verified with `/me` first, and the screen falls back to typed entry when the directory is disabled. Loading, error and retry states are included.
- **Role-aware navigation:** a navigation registry with capabilities that mirror the backend role matrix. A guard shows "Not available for your role" for pages a role can't use; the backend still enforces every permission. New modules, such as a future analytics section, are added as one registry entry.
- **API client:** a single `request()` that sends `X-User-Id` and normalises the backend error body into `ApiError` (status, code, message, details, run id, Retry-After). An unreachable backend becomes `network_error`. A 401 signs the user out with an explanation. There is one typed function per backend endpoint and TanStack Query, which never retries 4xx answers.
- **System page (administrator):** live `GET /ready` readiness and non-secret configuration.
- **Placeholders:** pages for later stages show an honest "Delivered in Stage N" message with no figures.

## Backend additions (documented first in `backend/docs/frontend_api_additions.md`)

- **A1 `GET /me`:** the validated user. Any active role; 401 otherwise.
- **A2 `GET /identities`:** active seeded users with id, name and role only, plus the non-authentication notice. It needs no identity and is controlled by the new setting `DEMO_IDENTITY_DIRECTORY` (default `true`), returning 404 when disabled.
- **Modified:** `config/settings.py` (the new setting, also shown in `public_dict`), `main.py` (one router added), and `tests/api/test_api_identity.py` (the route inventory extended by exactly `/me` and `/identities`; `/me` added to the 401 matrix).
- No other backend behaviour changed.

## Tests

| Suite | Result |
|---|---|
| Frontend `npm test` (Vitest, React Testing Library) | **27 passed**: API client 6, permissions and navigation matrix 11, identity screen and shell 10 |
| Frontend `npm run build` (tsc and Vite) | passes; JS 258 kB (83 kB gzip) |
| Backend offline `pytest -q` | **828 passed** (812 plus 16 new) |
| Backend integration `pytest -q -m integration` | **37 passed** |
| `npm audit` | 0 vulnerabilities (React Router 7 chosen over 6 to avoid two moderate advisories) |

## Visual verification (real backend, in-app browser)

- **Identity screen:** shows all five active users from `/identities`, and the inactive manager is not offered.
- **Manager:** workspace with Operations and Knowledge navigation, Approvals & Reviews visible, System hidden; pending indicator from live `/runs` counts; user menu with the non-authentication note.
- **Administrator:** System page with live readiness (database, checkpoints, credential, embedding model, vector index) and configuration; New Disruption and Approvals are hidden.
- **Mobile (375 px):** menu-button drawer and stacked panels.
- **Logs:** no browser console errors and no backend errors.

## Outstanding

- Stages 3–6 as planned. Next are A4 (case fields and `offset` on `GET /runs`) for the dashboard, then A3, A5 and A6 for the workspace; each will be documented before it is built.
- Nothing has been committed yet.
