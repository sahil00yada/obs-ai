# `pages/Incidents.tsx`

This directory listing page provides a searchable, paginated history of all anomalies the system has documented.

### `IncidentsPage()`
**Purpose:** Allows ops engineers to dig through past system failures.
**How it works:**
1. Manages internal React state for `service` (string search) and `statusFilter` (`open`, `resolved`, `false_positive`).
2. Invokes `useIncidents()` which connects to the REST API applying default `limit=20` pagination.
3. Renders basic interactive inputs to capture filtering keystrokes and updates the API Hook accordingly.
4. Loops over the returned dataset pushing each record through `<IncidentCard>` components.
5. Uses bounded math `Math.min() / Math.max()` logic bound to frontend "Next" and "Previous" interface buttons to cycle precisely through the backend pagination offset without overshooting bounds.
