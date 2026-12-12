# Tradely UI architecture

Tradely uses its own pitch-black color, Inter typography, navigation and component styles. `frontend/src/styles/tokens.json` supplies shared surface, spacing and chart colors. Controls use semantic buttons, links, inputs and dialogs with custom styles and visible focus. The application sidebar handles workspace navigation. The active workspace owns its symbol entry point and contextual controls.

Analytics organizes the instrument heading, overview chart, market statistics and watchlist around the selected listing. Workspace links control distinct views through the URL so users can return via browser history or open a view directly. The right sidebar shares the main watchlist and collapses at smaller widths. SuperView prioritizes a full-height chart. Its drawing controls, settings and indicator catalog open on demand.

The uploaded light and dark reference pages were inspected inside their archives. The dark reference supplied information hierarchy and relative proportions. Tradely uses its own panel structure, typography, visual components and responsive breakpoints. Captured CSS, JavaScript, logos and account state remain outside the application. See [Analytics redesign](ANALYTICS_REDESIGN.md) and [third-party licenses](THIRD_PARTY_LICENSES.md).
