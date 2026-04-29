# Frontend Hooks

## `useAuth.tsx`

React context + hook for JWT-based authentication state.

### Context shape
```typescript
{
  token: string | null;
  orgId: string | null;
  login(token: string): void;
  logout(): void;
}
```

- `token` and `orgId` are persisted to `localStorage` so sessions survive page refreshes.
- `login(token)` — decodes the JWT payload to extract `orgId`, stores both in state and `localStorage`.
- `logout()` — clears state and `localStorage`, causing the auth gate in `App.tsx` to redirect to `/login`.
- `useAuth()` must be called inside `<AuthProvider>`.

---

## `useApi.ts`

Centralized API client. All backend calls go through this hook — it automatically attaches the JWT from `useAuth()` and scopes requests to the authenticated org.

### Functions

| Function | Method + Path | Description |
|----------|--------------|-------------|
| `fetchStats()` | `GET /api/stats?orgId=` | Dashboard service health + incidents |
| `fetchIncidents(limit, offset)` | `GET /incidents?orgId=` | Paginated incident list |
| `fetchIncident(id)` | `GET /incidents/:id` | Single incident detail |
| `updateIncidentStatus(id, status)` | `PATCH /incidents/:id` | Update incident status |
| `fetchIntegrations()` | `GET /api/integrations` | List org integrations (JWT) |
| `createIntegration(name, type)` | `POST /api/integrations` | Create integration (JWT) |
| `fetchCommitReviews(limit, offset, severity?)` | `GET /api/commit-reviews` | List commit reviews |
| `fetchCommitStats()` | `GET /api/commit-stats` | Review severity aggregate counts |
| `triggerCommitPoll()` | `POST /api/commit-reviews/poll` | Manually trigger GitHub scan |
| `reReviewCommit(sha)` | `POST /api/commit-reviews/:sha/re-review` | Force re-review a commit |

All functions throw on non-2xx responses, passing the error up to the calling component for display.
