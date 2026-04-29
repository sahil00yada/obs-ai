# `App.tsx`

Root application component. Handles top-level authentication gating and client-side routing.

---

### Auth gate

Uses `useAuth()` hook — if no JWT token is present in localStorage, renders only the unauthenticated routes (`/login`, `/register`). All other paths redirect to `/login`.

### Authenticated layout

```
<div style="flex, dark background">
  <Sidebar />          ← persistent left navigation
  <main>               ← scrollable content area (max 1200px)
    <Routes>
      /                → DashboardPage
      /incidents       → IncidentsPage
      /incidents/:id   → IncidentDetailPage
      /integrations    → IntegrationsPage
      /commit-reviews  → CommitReviewsPage
      *                → redirect to /
    </Routes>
  </main>
</div>
```

### Pages

| Route | Component | Description |
|-------|-----------|-------------|
| `/login` | `LoginPage` | JWT login form |
| `/register` | `RegisterPage` | Org + user registration |
| `/` | `DashboardPage` | Live service health + incident summary |
| `/incidents` | `IncidentsPage` | Paginated incident list |
| `/incidents/:id` | `IncidentDetailPage` | Full incident detail with ranked causes |
| `/integrations` | `IntegrationsPage` | Integration management + ingest key display |
| `/commit-reviews` | `CommitReviewsPage` | Automated commit security review browser |
