# Frontend Pages

## `Login.tsx`

Sign-in form. POSTs `{ email, password }` to `POST /api/auth/login`. On success, calls `useAuth().login(token)` which persists the JWT and decodes `orgId`. Redirects to `/` on success.

---

## `Register.tsx`

Organization registration form. POSTs `{ orgName, email, password }` to `POST /api/auth/register`. Creates a new organization + admin user in one atomic operation. On success, calls `useAuth().login(token)`. Redirects to `/`.

---

## `Dashboard.tsx`

Main overview page. Calls `fetchStats()` on mount (polling every 30s).

Displays:
- **Service health table** — each integration with error rate, request count, and `healthy / degraded / down` status badge.
- **Recent incidents card list** — top incidents with LLM summary, confidence, and recommended action.

---

## `Incidents.tsx`

Paginated list of all `ResolvedIncident` records for the authenticated org.  
- Calls `fetchIncidents(limit, offset)`.
- Each row links to `/incidents/:id`.
- Supports status filtering UI.

---

## `IncidentDetail.tsx`

Full detail view for a single incident. Calls `fetchIncident(id)`.

Displays:
- Anomaly metadata (error rate, Z-score, request window).
- LLM summary.
- Ranked root causes with confidence bars and evidence quotes.
- Recommended action + fix command.
- Status update controls (resolve / mark false positive).

---

## `Integrations.tsx`

Integration management page.  
- Lists existing integrations via `fetchIntegrations()`.
- Provides a form to create a new `CUSTOM_APP` integration via `createIntegration()`.
- Displays the generated `ingest_api_key` after creation — **this is the only time it is shown unmasked**.
- Shows example `curl` snippet for sending logs using the key.

---

## `CommitReviews.tsx`

Automated commit security review browser.  
- Calls `fetchCommitReviews()` with optional severity filter.
- Shows aggregate stats from `fetchCommitStats()` (total, critical, warning, clean counts).
- Each review card shows commit SHA, message, author, severity badge, and expandable findings (security issues, performance issues, unusual patterns, code quality).
- Manual "Scan Now" button calls `triggerCommitPoll()`.
- "Re-review" button calls `reReviewCommit(sha)` for a fresh analysis.

---

## `Services.tsx`

Standalone service browser page. Calls `fetchStats()` and shows a detailed table of all integrations with real-time health metrics. Used as an alternative full-page view to the dashboard summary.

---

## `types.ts`

Shared TypeScript interfaces for frontend API response shapes:

| Type | Description |
|------|-------------|
| `ServiceStats` | Per-integration health: `service`, `total`, `errors`, `error_rate`, `status` |
| `RankedCause` | LLM root cause: `cause`, `confidence`, `evidence`, `fixCommand?` |
| `LLMAnalysis` | Full analysis: `summary`, `rankedCauses[]`, `recommendedAction`, `confidenceOverall` |
| `AnomalyData` | Z-score event snapshot with `windowStats` |
| `Incident` | Full incident record with `anomaly_data` and `analysis_data` |
| `DashboardData` | `/api/stats` response: `services[]`, `incidents[]`, aggregates |
