# `pages/Dashboard.tsx`

This acts as the root `/` page of the frontend bringing together KPI cards, sparking charts, service lists, and open incidents into a unified birds-eye view.

### `DashboardPage()`
**Purpose:** Aggregates top-level statistics dynamically and visualizes system health.
**How it works:**
1. Calls `useDashboard(15000)` establishing a live, 15-second polling loop feeding fresh backend data.
2. Attaches a `useCountdown` hook to provide the user visual feedback of the live polling reload tempo.
3. Leverages `recharts` to render a minimalist `AreaChart` mapping out the fluctuation of the global error rate over recently closed anomalies in the `sparkData` transform.
4. Spawns an internal grid of 4 `KpiCard`s representing total active services, raw open/total incident counts, and the aggregate ML diagnostic confidence average.
5. Injects the `ServiceTable` and a mapped list of `IncidentCard` instances underneath into a simple responsive dual-column grid.
