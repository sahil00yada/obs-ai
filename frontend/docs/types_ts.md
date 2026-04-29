# `types.ts`

This file manages the Typescript interface parity bridging what the backend API returns to the shape the React components expect when rendering.

### Defines the following interfaces:
- `ServiceStats`: Represents health statuses and latency percentiles shown on the main dashboard charts.
- `RankedCause`: An LLM-derived reason for an incident containing a string cause and numeric confidence rating.
- `LLMAnalysis`: Represents the aggregated LLM object detailing outage summaries.
- `AnomalyData`: Captures Z-Scores and the strict 30-second window metric metadata.
- `Incident`: The encompassing object linking all aforementioned models under a single system event ID.
- `DashboardData`: The unified payload containing rolling `totalIncidents` and `services` counts returned by the `/api/stats` endpoint.
