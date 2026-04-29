# `components/ServiceTable.tsx`

A clean, tabular React component for rendering a list of currently active services and their baseline health metrics.

### `ServiceTable({ services })`
**Purpose:** Renders the "Service health — last 5 minutes" grid.
**How it works:**
1. Renders an `EmptyState` prompt if zero services exist gracefully instructing the developer to run `npm run simulate`.
2. Maps over the provided array of `ServiceStats` building out HTML `<table>` rows for each.
3. Translates raw floating point error rates into a visually understandable colorized horizontal bar inside the table cell (Green for `< 2%` errors, Yellow for `< 10%`, Red otherwise).
4. Emits formatted latency speeds (Avg latency, P95).
5. Uses `date-fns` `formatDistanceToNow` to provide human-readable relative timestamps under the "Last seen" column.
