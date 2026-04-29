# `pages/Services.tsx`

This page abstracts the top-level Dashboard system health out into a dedicated screen focusing explicitly on granular data visualizations and global metric rankings.

### `ServicesPage()`
**Purpose:** Provides visibility into the statistical telemetry representing everything currently running.
**How it works:**
1. Binds against `useDashboard(15000)` identical to the homepage.
2. Transforms the ingested API `ServiceStats` list heavily for use in `recharts`.
3. Renders two `<BarChart>`s using `<ResponsiveContainer>` from the `recharts` library.
   - The first plots literal percentages of Error Rates sorted descending. Automatically maps CSS color overrides matching severity thresholds.
   - The second pairs "Average Latency" overlapping with "P95 Percentile Latency" ensuring slow outliers can be visually differentiated easily from average healthy traffic.
4. Mounts the `<ServiceTable>` globally below the metrics visualizations.
