# `main.tsx`

This file is the Vite/React bootstrap entrypoint.

**Purpose:** Mounts the React application tree into the Browser's DOM.
**How it works:**
1. Finds the `<div id="root">` element inside the `index.html`.
2. Wraps the top-level `<App />` within React's `StrictMode` (to catch warning/legacy lifecycle errors) and `BrowserRouter` (to enable client-side routing logic).
3. Evaluates the initial render.
