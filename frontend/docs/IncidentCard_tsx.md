# `components/IncidentCard.tsx`

This React component is responsible for rendering an individual system anomaly as an interactable card within the UI.

### `IncidentCard({ incident, expanded, onStatusChange })`
**Purpose:** Displays the high-level metadata of an anomaly, LLM root cause analysis breakdown, and quick action buttons.
**How it works:**
1. Manages its own internal `open` state to smoothly toggle the accordion expansion.
2. Formats mathematical timestamps and extracts specific percentiles from the raw `incident.anomaly_data`.
3. Renders a concise header strip showing the `Service Name`, current `StatusBadge`, and the `ConfidenceBar`.
4. If expanded, it loops over `analysis.rankedCauses` rendering each cause sequentially.
5. Highlights any `fixCommand` strings by rendering them in green code blocks alongside an interactive "copy" button utilizing the native `navigator.clipboard` browser API.
6. Displays the `recommended_action` in a stark yellow warning block.
7. Renders the action row (View full detail, Mark resolved, False positive) relying on `handleStatus(status)` to make `useApi` backend calls on user click.
