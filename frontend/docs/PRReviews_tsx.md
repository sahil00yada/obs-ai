# `pages/PRReviews.tsx`

This page is responsible for managing the automated GitHub Pull Request analysis dashboard. It displays detailed findings about security vulnerabilities and performance flaws the LLM agents noticed prior to merging.

### `FindingRow({ finding })`
**Purpose:** A sub-component rendering a singular AI-identified problem.
**How it works:** Outputs severity emojis, precise affected `filename`, AI reasoning (`description`), and any literal code fixes or suggestions. It colors the background/border depending on the finding severity (`critical`, `warning`, `info`).

### `PRReviewCard({ review, onReReview })`
**Purpose:** Renders an interactive accordion encompassing the entirety of a Pull Request LLM audit.
**How it works:**
1. Computes total additions/deletions mapped across all touched files.
2. Formats a header providing `pr_title`, `status`, and clickable deep links straight out to `github.com`.
3. Displays an executive summary from the LLM.
4. If toggled open, maps over `securityIssues`, `codeQualityIssues` and structurally displays `.map(<FindingRow />)`.
5. Surfaces an interactive `↻ Re-review` button utilizing `triggerReReview(prNumber)` ensuring developers can manually force a fresh LLM evaluation if they've pushed a fix commit up.

### `PRReviewsPage()`
**Purpose:** Master page hosting the global paginated list of PRs.
**How it works:**
1. Retrieves top-level KPI metrics via `usePRStats()`.
2. Establishes severity filters (`all`, `critical`, `clean`).
3. Surfaces a globally executable `⚡ Scan GitHub Now` button that sends a POST call to `/api/pr-reviews/poll` instructing backend servers to immediately bypass sleep states and query Github manually for new Pull Requests right now.
