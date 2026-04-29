# `components/UI.tsx`

This module is a collection of stateless, generic, reusable styled React components that construct the visual foundation of the dashboard.

### `StatusBadge`
Takes a `status` string (`healthy`, `down`, `open`, etc.) and returns a pill-shaped graphical tag. Dynamically looks up CSS color values inside an exported `STATUS_COLORS` lookup dictionary mapping text severity to vibrant hex codes.

### `ConfidenceBar`
Takes a generic numeric `value` ranging from 0.0 to 1.0 and visually renders an animated horizontal progress bar. Color shifts from Green -> Yellow -> Red dynamically based on how confident the metric is.

### `Card`
A primitive layout wrapper applying boilerplate padding, subtle grey borders, and a dark `#161b22` github-style background container.

### `KpiCard`
An opinionated widget extending `Card` to show a small uppercase Label, a massive focal `value` number, and an optional subtitle to display high-level metrics cleanly.

### `SectionTitle`
Standardized text hierarchy element rendering small, tracking-spaced uppercase text.

### `Spinner` / `EmptyState` / `ErrorMsg`
Standard utility elements handling the visual representations of async loading gaps, missing list data (0 items found), and fatal fetch errors.

### `Tag` / `Divider`
Primitive styling elements creating inline code-esque blocks and thin horizontal separators.
