# `components/Sidebar.tsx`

This is the primary navigation shell component spanning vertically on the left edge of the screen.

### `Sidebar()`
**Purpose:** Provides consistent application routing links and branding.
**How it works:**
1. Loops through a static array of route descriptors (`NAV`) containing URLs and Unicode icons.
2. Uses standard React Router `NavLink` elements that intelligently apply an "active" styling (brighter colors and slightly bolder fonts) natively if the browser URL currently matches their `to` property.
3. Houses a small footer reminding developers of the local port assignments (`Backend: 3000`, `Frontend: 5173`).
