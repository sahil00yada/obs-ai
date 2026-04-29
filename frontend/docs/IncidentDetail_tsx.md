# `pages/IncidentDetail.tsx`

This page is responsible for rendering the deep-dive isolated view of a single historical anomaly, accessible via `/incidents/:id`.

### `IncidentDetailPage()`
**Purpose:** Displays the full `IncidentCard` default-expanded, alongside the raw JSON debugging context the LLM saw.
**How it works:**
1. Extracts the `:id` parameter from React Router's `useParams()`.
2. Passes the parsed ID into `useIncident()` to fetch the incident record.
3. Renders a back button, `<StatusBadge />`, and explicit string-formatted timestamps.
4. Mounts the `<IncidentCard incident={inc} expanded />` component to force it totally open, exposing the LLM AI breakdown to the user.
5. Emits a `<pre>` block rendering `JSON.stringify` on the `inc.context_data`. This enables developers to manually audit exactly what Github Code diffs and Database connection stats the Anthropic/OpenAI bots were fed during the anomaly window.
