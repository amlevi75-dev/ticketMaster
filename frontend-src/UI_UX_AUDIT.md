# ParkMaster — UI/UX Design Audit

**Scope:** `frontend-src/` (React 18 + Vite SPA, plain CSS, Recharts, bilingual EN/HE with RTL)
**Date:** 2026-11-28
**Method:** Full source review of all 12 pages, 3 shared components and 8 stylesheets, plus inspection of the **rendered production bundle** (`../dist`, verified to match current source) at 1440×900, 820×1180 and 390×844, for three roles (user, IT staff/admin, signed-out).
**Skills applied:** Impeccable (critique rubric: Nielsen heuristics, cognitive-load checklist, "Operate" mode), Web Interface Guidelines (Vercel rule set), UI UX Pro Max (priority rule table, design-system search for "internal IT helpdesk ticketing dashboard", Hebrew/Latin type search), Taste (its "one system" rules: one button pair, one link look, no emoji icons, no horizontal scroll at 390, 44px targets, visible focus). Taste is written for marketing sites. Only its system-level and quality rules apply to an internal tool. Its photography and effects rules don't apply here, so they aren't used.

> **How the app was rendered.** The backend in this package needs a migrated, live Postgres (`modules/database.py` is the Postgres version), and none is available. To render the real UI, the built `dist/` was served **unmodified** from a scratch directory, with a small mock of the `/api/v1` endpoints. The mock returns data shaped exactly like what each page reads. Screenshots were taken with the Impeccable `shot` tool driving Brave (Chromium). **No project file was modified.**
>
> **Limitations, stated plainly:**
> - Mock data was invented, so findings about *content*, such as whether an internal note is visible to a reporter, are **not** claimed. Every finding below is about layout, styling or interaction code, which behaves the same with any data. Where a finding depends on backend data, the backend code was checked (for example, activity strings in `routes/api_tickets.py`).
> - Hebrew/RTL was reviewed in code only. The screenshot tool can't preset `localStorage.ym_lang`.
> - Pie charts appear blank in the screenshots because Recharts' entry animation was still running at capture time (the line chart shows a half-drawn line). This is a capture artifact, **not** a finding.
> - Hover, focus and keyboard behaviour were assessed from code, not by live interaction.

---

## A. Executive summary

ParkMaster is a **functionally thoughtful, visually dated internal tool.** The code shows unusually careful UX thinking: URL-driven filters, role-scoped dashboards, inline reasons for disabled actions, internal notes marked visually, logical CSS properties for RTL, `prefers-reduced-motion`, and visible `:focus-visible`. The *behaviour* is above average for an in-house helpdesk.

The *visual layer* falls well short of that. It's a Bootstrap-4 palette (`#0d6efd`, `#28a745`, `#ffc107`, `#17a2b8`) laid over a navy shell. Every card gets the same heavy navy header, so nothing on the page outranks anything else. Several **real rendering bugs ship today**:

1. **CSS cascade-order bug.** `global.css` is imported after the page stylesheets, so it silently overrides them. The navbar **Sign out button is effectively invisible** (1.07:1 contrast). The Admin **People search box stretches across the whole card header**. The `select-inline` and `select-role` sizing is lost.
2. **Active navigation item is unreadable.** Dark green `#1a5d1a` on navy is 1.99:1, so the one thing the sidebar must communicate is the hardest thing to see.
3. **Tables are clipped, not scrolled, below desktop width.** `.card { overflow:hidden }` cuts off columns at 820px and 390px. Assignee, Reporter and Created become **unreachable** on tablet and phone.
4. **Task statuses have no badge styles** (`pending`, `completed`, `cancelled`), so they render as bare text next to coloured priority pills.
5. **Mobile overflows horizontally.** The navbar is 457px wide on a 390px screen, and Sign out sits off-screen.

**Verdict:** The information architecture and workflows are sound and don't need rethinking. The **visual system needs a redesign, not a polish.** Fixing the five bugs above is roughly a day of work and removes the worst problems. A new token set, type scale and card/table component would then lift the product from "Bootstrap admin template" to a credible, calm operations tool.

**Overall design maturity: 4.5 / 10**

---

## B. Design scorecard

| Dimension | Score | Why |
|---|---|---|
| **Visual design** | **4** | Clean, but generic: a Bootstrap-4 palette, an emoji logo (🎫), and a navy header on every card that flattens hierarchy. The dashboard opens with ten near-identical metric tiles in six colours. Nothing says "this product" rather than "an admin template." |
| **User experience** | **6** | Strong fundamentals: URL-as-state filters, role-aware dashboards, "why is this disabled" hints, @mention picker with keyboard support, close-own-ticket for reporters. Weakened by: every row click opens a **new browser tab**, the staff "Update ticket" panel is buried at the bottom of the right column, and there's no pagination or server search. |
| **Typography** | **4** | Segoe UI/Arial system stack (renders as Arial/Liberation on non-Windows), 15px base. There's no type scale: sizes are ad-hoc rems (0.68–2rem) scattered across files. All-caps 0.72–0.78rem labels everywhere (badges, table heads, metric labels, nav sections) create noise. Ticket numbers use Courier New, which wraps mid-number in tables. |
| **Color system** | **3** | Tokens exist but are bypassed: dozens of raw hexes in components, `--muted` referenced 5× but **never defined**, and brand red `#e94560` reused for "Total", ticket numbers, focus rings and the first chart slice. Semantic failures: yellow `#ffc107` text at 1.63:1, info/ok badges at about 3:1, and "Closed" is green on the staff dashboard but grey on the user dashboard. |
| **Layout** | **5** | A sensible two-column shell, and the ticket detail grid is good. But every card has equal weight, the dashboard is one long stack of 10 tiles + 6 cards, and new-ticket uses only 780px of a 1230px canvas with dead space to the right. |
| **Navigation** | **6** | Clear sectioned sidebar with role-scoped items and a thoughtful fix for "All vs My tickets" highlighting. Weakened by the unreadable active state, full page reloads from `<a href>` links (brand, alert CTA, empty state, linked chips), forced new tabs, and no breadcrumb from ticket → task → ticket. |
| **Component consistency** | **4** | Four different link/button looks: underlined `.btn` anchors vs non-underlined `<button>`s, plus `.text-btn` and `.link-btn`. Three "chip" variants. Duplicated CSS blocks (`.lang-switch`, `.comment-*`, `.text-btn`, `.task-mini-*`, `.head-actions` each defined twice). Inline styles in `EditableSubject`. Hard-coded Hebrew strings inside components instead of `strings.js`. |
| **Responsiveness** | **3** | One breakpoint (760px) for the shell. Tables clip instead of scrolling. The mobile header overflows the viewport, filters become an 8-field vertical wall, and the dashboard becomes about 3,900px of scrolling on a phone. Tablet keeps the 210px sidebar, which squeezes tables into 4-line rows. |
| **Accessibility** | **4** | Good intent: `:focus-visible`, labelled inputs, `role="progressbar"`, `aria-pressed` on the language toggle, logical properties for RTL. Real failures: contrast (nav 1.99, Sign out 1.07, status badges about 3.0), clickable `<tr>` with no keyboard path, no skip link, no `aria-live` on success/error notices, English-only `aria-label`s, the mention listbox has no `aria-activedescendant`, and `window.prompt` for password reset. |
| **Overall design maturity** | **4.5** | Thoughtful behaviour wrapped in a template look with shipping CSS bugs. The foundations (tokens file, i18n, logical props) make a systematic redesign cheap. |

---

## C. Detailed findings

Priority key: **Critical** = broken or inaccessible today · **High** = significant usability or quality cost · **Medium** = noticeable friction or inconsistency · **Low** = refinement.

### C.0 Global / shell (Layout, global.css)

| # | Issue | Why it's a problem | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| G1 | **CSS cascade-order bug.** `main.jsx` imports `./App` (which pulls in every page and Layout CSS) *before* `./styles/global.css`. The built CSS confirms `.btn-ghost` (byte 15017) and `.input,.select` (15292) come after `.btn-on-dark` (587), `.search` (2433) and `.select-role` (2360). | Same-specificity rules in global.css win. **Sign out renders `#1f2430` on navy (1.07:1)**, the Admin "People" search fills the whole header and squeezes the title, and inline/role select sizing is lost. | Import `global.css` first in `main.jsx`, or move overrides into `@layer base, components, pages`. | Restores three broken components in one line, and stops future overrides from silently failing. | **Critical** |
| G2 | **Active nav item is `#1a5d1a` on `#16213e` (1.99:1).** Section labels are `#46536a` on navy (2.13:1). | WCAG AA needs 4.5:1. "Where am I" is the sidebar's one job. In screenshots the active item is the *least* legible item. | Use a light accent (for example `#7dd3a8` or white) plus a 3px indicator bar and a lighter background chip. Raise section labels to at least `#8b97ab`. | Instant orientation, and AA compliance. | **Critical** |
| G3 | **Mobile header overflows** (rendered 457px at 390px viewport). Brand, language toggle, role chip, name and Sign out all sit in one non-wrapping row. | Horizontal scroll on every page, and Sign out is off-screen. | Below 760px, collapse the user name, role chip and language into a single avatar menu. Keep the brand and menu button only. | No sideways scroll, and a usable header on phones. | **Critical** |
| G4 | **Emoji logo** (🎫) in the navbar and on login. CSS tries to colour it (`color: var(--red)`/`var(--warn)`), which has no effect on emoji. | Renders differently per OS (Segoe vs Noto vs Apple), reads as a placeholder, and is flagged by UI UX Pro Max ("no emoji as icons") and Taste. Product naming is also inconsistent: `index.html` says *TicketMaster*, `branding.js` says *ParkMaster*, CSS comments and `package.json` say *YardMaster*, and the tab flashes "TicketMaster" before JS runs. | Commission or draw a simple SVG mark, set `<title>` in `index.html` to the real name, and unify naming. | A credible, consistent identity. | **High** |
| G5 | **Every card has a solid navy header** (`.card-header` background `--navy`). | All 6–9 cards on a page share the strongest visual weight, so nothing leads (Impeccable "visual noise floor"). Heavy dark bars also fight the dark sidebar. | Use light card headers (title in 600 weight, `--text`, 1px bottom border). Reserve dark or tinted surfaces for one hero element per page. | Clear hierarchy, and a calmer, more premium feel. | **High** |
| G6 | **Anchors styled as `.btn` are underlined** ("New ticket", "Back to tickets", "Create task", "Review them"). `<button>.btn` is not. | Two looks for one component, so the primary CTA "New ticket" looks like a hyperlink inside a button. | Add `text-decoration:none` to `.btn`. | Consistent buttons. | **High** |
| G7 | **`--muted` is undefined** (5 uses: login divider, mention username, label-note, field-guide, mention-empty). | These fall back to inherited colour. The "Please include:" note and guide bullets render in full-strength text instead of muted. | Alias `--muted: var(--text-muted)` or replace the references. | Intended hierarchy restored. | **Medium** |
| G8 | **No skip link**, and `<main>` isn't focus-targetable. | Keyboard users tab through about 10 nav items on every page. | Add "Skip to content" as the first focusable element. | WCAG 2.4.1. | **Medium** |
| G9 | **Duplicate CSS blocks.** `.lang-switch`/`.lang-btn` appear twice in Layout.css with different values. `.comment-meta`, `.comment-actions`, `.text-btn`, `.comment-edit`, `.task-mini-*` and `.head-actions` appear twice in Tickets.css. | Whichever comes last wins, which makes it unclear which values are intended. | Deduplicate. | Maintainability. | **Low** |
| G10 | **Language toggle labels are plain text.** Fine, but `aria-label="Language"` and other ARIA labels ("View", "Time period", "Status", "Search people", "Role for …") are English-only. | Hebrew screen-reader users hear English. | Route all ARIA strings through `t()`. | i18n parity. | **Medium** |

### C.1 Login

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| L1 | A generic centred card on pure white, with an emoji icon and no brand presence. | It's the first impression and reads like a template default. White on white makes the card's shadow do all the work. | Use a tinted or brand background (navy panel with a subtle pattern, or a split layout with the product name and one line about what it's for). Add a real logo. | Sets a professional tone. | **Medium** |
| L2 | "Sign in" is disabled until both fields are filled (rendered as a washed-out `opacity:.6` blue). | A disabled primary button gives no reason why. Web Interface Guidelines say the submit button should stay enabled and validate on submit. | Keep it enabled. Show inline "Enter your username" errors on submit. | Clearer feedback. | **Low** |
| L3 | `autoFocus` on username; the error alert has `role="alert"` (good). | Fine on desktop. On mobile it pops the keyboard over the SSO button when SSO is enabled. | Only autofocus when SSO is off and the pointer is fine. | Mobile comfort. | **Low** |

### C.2 Dashboard: staff/admin view

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| D1 | **Ten metric tiles in two rows**, each a different colour (red, yellow, green, teal, teal, red; then teal, red, yellow, green). "Total" is brand red, and "Total tasks" is also red. | Colour carries no consistent meaning: red means total in one place and unassigned/danger in another. Ten equal tiles fail the ≤4-chunk rule. Yellow numbers are 1.63:1. | Use **one KPI strip of 4–5 numbers** in neutral ink. Use colour only for the one metric needing attention (Unassigned > 0). Add a delta or sparkline per KPI. Put task stats in a secondary, smaller row or a separate card. | The dashboard answers "is anything on fire?" in one glance. | **High** |
| D2 | **Mislabeled column.** In "IT staff performance" the second column header uses `t('dashboard.assignedToMe')`, so it reads **"ASSIGNED TO ME"** for each person's total. | It's simply wrong and confuses anyone reading the table. | Use a dedicated "Assigned" string. | Correctness. | **High** |
| D3 | The "Assigned to me" table rows open each ticket in a **new tab** (`window.open(..., '_blank')`). This happens on every list in the app. | Tab sprawl. Cmd-click, middle-click and copy-link don't work because rows aren't links. Rows aren't reachable by keyboard. | Make the ticket number and subject a real `<Link>`. Make the whole row clickable via a stretched link. Open in the same tab and let the user choose a new tab. | Native browser behaviour and keyboard access. | **High** |
| D4 | Pie chart with a right-aligned legend whose **text is coloured** in the slice colours (yellow "Software" at 1.63:1). Eight Bootstrap colours. | Pie charts are poor for comparing six categories. Coloured legend text is unreadable. | Use a horizontal bar chart sorted by count, with labels in ink and the value at the bar end. Use one hue with emphasis on the top item, or a validated categorical palette. | Faster comparison, and accessible. | **Medium** |
| D5 | SLA section: a 2-column grid with three priorities, which leaves "Low" orphaned under "High". Bars are green/red with a hard 80% threshold that isn't explained. | An uneven grid. Colour-only status, and no visible target line. | Show three columns (one per priority), or a compact table: priority × first-response % × resolution %, with a target tick on each bar and "target 80%" shown. | Scannable compliance. | **Medium** |
| D6 | The unassigned alert's "Review them" is an `<a href>`, so the whole SPA reloads. | Slow, with a flash of the loading state. | Use `<Link>`. | Snappier. | **Low** |
| D7 | The loading state is a single grey "Loading…" line, and the whole page swaps on every period/team change. | Layout jumps, and the filters disappear while loading. | Keep the header and filters mounted. Use skeleton tiles and dim the stale data while refetching. | Perceived speed and stability. | **Medium** |
| D8 | Mobile: all 10 tiles stack one per row, so the page is about 3,900px tall. | Excessive scrolling. | Use a 2-column tile grid on phones, and collapse secondary tables behind tabs. | Usable on a phone. | **Medium** |

### C.3 Dashboard: basic user view

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| U1 | Four big coloured numbers plus a table that duplicates "My tickets". | For someone who files 1–2 tickets a month, counts aren't useful. They want "what's happening with my ticket" and "open a new one". | Lead with a prominent **"Report a problem"** action and a list of *active* tickets with the latest staff reply snippet and status. Move totals to a small summary line. | Matches the user's real goal and reduces navigation. | **Medium** |
| U2 | "Closed" is grey here but green on the staff dashboard. "Resolved" is green here. | Inconsistent semantics. | Use one status colour map everywhere, from the badge tokens. | Learnability. | **Low** |

### C.4 Tickets list

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| T1 | **Table clipped at tablet and phone widths.** The card has `overflow:hidden`. At 820px, Assignee, Reporter and Created are cut off. At 390px everything after Priority is gone, with **no way to scroll**. | Data is inaccessible on tablet and phone. | Wrap tables in `overflow-x:auto` containers. Below 760px, switch to stacked ticket cards (number + status on line 1, subject on line 2, meta on line 3). | Works on every device. | **Critical** |
| T2 | **Eight filters are visible at once** (search, status, category, room, assignment, assignee, team, sort), plus a 3-way view toggle, *plus* the sidebar's "All tickets / My tickets". | About 12 controls before the first row. That's over the working-memory limit, and two different controls (sidebar and toggle) do the same thing. | Keep Search, Status and Assignee visible, and put the rest behind a "More filters" disclosure with an active-count badge. Show active filters as removable chips. Remove the duplicate view toggle, or the sidebar sub-items. | Less cognitive load, and a clearer state. | **High** |
| T3 | Ticket numbers (`TKT-2026-0412`, Courier New) **wrap onto two lines** at 1440px. Dates wrap onto two lines. "Assigned to" wraps. | Ragged rows double the row height and slow scanning. | Use `white-space:nowrap` on ID, date and badge columns, a tabular-nums sans for IDs, and shorter relative dates ("2d ago", with the full date in a tooltip). | Denser, cleaner table. | **High** |
| T4 | Search is **client-side only** over whatever was loaded, and there's no pagination. | It breaks silently once the list is large, and searching a closed ticket under "Not closed" returns nothing with no hint why. | Use server-side search across all statuses (or a hint like "Searching open tickets only"), plus pagination or virtualisation. | Search users can trust. | **High** |
| T5 | Six badge colours, and priority *and* status are both full-saturation pills side by side. | Two loud pills per row compete with the subject, which is the most important text. | Use a quiet priority treatment (a dot or icon plus text). Use soft-tint status pills (tinted background, dark text) with at least 4.5:1 contrast. | The subject leads, and badges become accessible. | **Medium** |
| T6 | The page title uses `t('dashboard.assignedToMe')` and the search label uses inline `lang === 'he' ? …` strings. | i18n drift: strings live outside `strings.js`. | Centralise. | Maintainability. | **Low** |

### C.5 Ticket detail

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| V1 | **Status is only shown inside the "Description" card header.** It's missing from the page header and the Ticket information list. | Status is the first thing anyone wants to know. A badge on a navy bar next to "Description" is semantically odd. | Put a header row under the title: status, priority, assignee and SLA timer, with quick-change controls for staff. | Instant orientation. | **High** |
| V2 | **The staff "Update ticket" panel is the 4th card in the right column** (y ≈ 960px at 1440). On mobile it sits at the very bottom, after activity. | The most frequent staff action needs the most scrolling. | Move status/assignee/priority to the header (V1) as inline selects that save on change with an undo toast. Keep Team and Category in a compact "Details" panel. | Fewer clicks per ticket, which matters most for staff throughput. | **High** |
| V3 | Comment composer: "Add comment" sits disabled at opacity .6 until text exists. The internal-note checkbox is below the hint and easy to miss. | Risk of posting an internal note publicly. A washed-out button looks broken. | Use a segmented toggle **Reply / Internal note** above the textarea, which tints the composer amber in internal mode. The button label follows: "Send reply" / "Add internal note". | Prevents a costly privacy mistake. | **High** |
| V4 | Activity shows raw backend strings in grey chips: `changed status to in_progress`, `deleted a comment`, `ticket_created`-style keys (confirmed in `routes/api_tickets.py`). | Not translated for Hebrew, uses snake_case values, and the chip treatment adds noise. | Map actions to i18n templates ("Dana changed status **Open → In progress**"). Interleave activity with comments as a single timeline. | A readable history in both languages. | **Medium** |
| V5 | Team shows the raw id **"it"** in Ticket information. | It reads like a bug. | Show the team display name (`name`/`name_he`). | Polish. | **Medium** |
| V6 | The inline "Edit" subject control is a tiny blue text link in the H1, with inline styles and hard-coded EN/HE strings. | Hard to hit (not 44px) and inconsistent. | Use a pencil icon button with an `aria-label`, revealed on hover/focus, and strings from `strings.js`. | Consistency and a11y. | **Low** |
| V7 | File upload is a raw `<input type="file">` inside an `.input` frame (the "Choose File / No file chosen" native look). | The most "unstyled" element on the page. No drag-and-drop and no progress bar. | A drop zone ("Drop files or browse"), a per-file progress bar, and file type icons. | Feels finished, and faster to attach screenshots. | **Medium** |
| V8 | Comment delete uses `window.confirm`. Edit/Delete links are 0.8rem text. | The native confirm dialog doesn't match the UI and isn't localised in some browsers. The targets are small. | A small popover confirm or an undo toast, with an overflow "⋯" menu per comment. | Consistency. | **Low** |
| V9 | Success notice "Ticket updated" is a static green alert at the top with no `aria-live`. It never dismisses. | Screen readers don't announce it, and it lingers. | Use a toast region with `aria-live="polite"` that auto-dismisses. | Feedback for everyone. | **Medium** |
| V10 | Six stacked cards in the left column, all with navy headers. | It looks like a form, not a conversation. | Description becomes the "first message" of a single conversation thread. Attachments become inline chips in that message. The right rail holds properties. (This is the Zendesk/Linear pattern.) | Faster to read a ticket's story. | **High** (redesign) |

### C.6 New ticket

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| N1 | **Field order.** On-behalf-of → (team problem type) → Team → Subject → Description → Priority/Category/Room → Department → sub-forms → Asset. The team-level problem type appears *before* Team is chosen, and category-specific sub-forms appear after Department. | Users decide the most specific thing before the general one, and the form jumps around when a category is picked. | Reorder: **Team → Category → (category sub-form) → Subject → Description → Location (room, department) → Asset → Priority**. Or split into 2 steps: "What's it about?" then "Details". | Logical flow and fewer corrections. | **High** |
| N2 | The description guidance "Please include:" sits above the textarea, while the four bullet points sit *below* it. | The instruction is split across the control. | Put the guidance in the placeholder or in a collapsible "Tips" block beside the field. On desktop, use the empty right 450px for a "What makes a good ticket" side panel. | Better ticket quality, and the space gets used. | **Medium** |
| N3 | The requester sets Priority (default Low). | Users can't judge priority reliably and tend to mark everything high. The Hardware sub-form already asks "impact". | Replace it with impact/urgency questions in plain language, and derive priority on the server or let staff set it. | Better triage data. | **Medium** |
| N4 | Errors appear only as one alert at the top, and native `required` bubbles show per field. | Mixed patterns. The native bubble isn't styled and is localised by the browser. | Inline error under each field, and focus the first invalid field on submit. | Clear, consistent validation. | **Medium** |
| N5 | `newAccountGuide: 'TBD'` is shipped to users in both languages (`strings.js:207, 609`). | Placeholder copy is visible in production. | Write the guidance, or hide the hint until it exists. | Professionalism. | **Medium** |
| N6 | No unsaved-changes guard. Cancel navigates away immediately. | A long description is lost to one misclick. | Use a router `beforeunload`/blocker when the form is dirty. | Prevents data loss. | **Low** |

### C.7 Tasks list, task detail and new task

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| K1 | **No badge styles exist for task statuses** `pending`, `completed` and `cancelled`. They render as bare uppercase text, while In progress gets a yellow pill. | Looks broken, and "PENDING" disappears in the row. | Add task status tokens to the shared status map. | Consistency. | **High** |
| K2 | Overdue is shown as red text "2026-11-25 — overdue" in the Due column. | It works, but it wraps and is only noticeable through colour plus the word. | Add an "Overdue · 3d" pill plus a row-level left accent. Sort overdue tasks first by default. | Urgency is visible. | **Medium** |
| K3 | The task view's Status panel is a separate card with a select and an "Update" button. Comments come after it. The rule "comment required before completing" is explained only after selecting. | Users pick "Completed", see the block, scroll to comment, then scroll back. | Combine them: "Complete task" opens the comment composer pre-focused with "Completion note (required)". | One step instead of three. | **Medium** |
| K4 | The task view has no breadcrumb back to its ticket beyond a small "Attached to TKT-…" line in the description, and "Back to tasks" always goes to the list. | Context switching (the Impeccable "context switch" violation). | Use a breadcrumb: Tickets › TKT-2026-0412 › TSK-0031. | Easy round trip. | **Low** |
| K5 | Linked-ticket chips in the table are `<a>` tags styled as grey chips with an underline. A link to `/request/:id` remains for a feature that has been removed (per the README). | Dead route, and a third chip style. | Remove the request branch, and use the same link style as elsewhere. | Cleanliness. | **Low** |

### C.8 Analysis

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| A1 | The "148 rows" count chip looks like a button and uses database jargon ("rows"). | Confusing affordance and wording. | Say "148 tickets in period" as plain text in the header. | Clarity. | **Medium** |
| A2 | A pie chart again for status breakdown, with a coloured legend. The line chart uses Bootstrap blue and yellow (yellow line at 1.63:1 on white), X-axis labels are full ISO dates, and there's no summary number. | Hard to read, and "Open" being yellow clashes with the badge colour (teal) for Open. | Use bars for breakdowns. For trends, use an area or line chart with series colours that **match status badge colours**, short date ticks ("Nov 5"), and a headline number with change versus the previous period. | Charts that agree with the rest of the UI. | **Medium** |
| A3 | "Where tasks come from" is a single-series horizontal bar chart with a legend saying "From tickets". | The legend adds nothing for one series. The chart is very large for three bars. | Drop the legend and cap the height. Or merge it into the breakdown view. | Less noise. | **Low** |
| A4 | Changing any filter fetches and re-renders, but the "Break down" options come from the *previous* response. | A brief inconsistent state. | Keep the available views static per entity on the client. | Stability. | **Low** |
| A5 | No export (CSV/PNG). | Analysis pages in ops tools are usually consumed in meetings. | Add a CSV export of "The numbers". | Utility. | **Low** |

### C.9 Administration

| # | Issue | Why | Recommendation | Benefit | Priority |
|---|---|---|---|---|---|
| M1 | **People search input fills the entire card header** because of the cascade bug G1. The "People" title is squeezed to its left edge. | Looks broken. | Fixed by G1, then give the toolbar a proper header layout (title, count, search on the right). | Polish. | **Critical** (via G1) |
| M2 | **Role and team changes apply immediately on select change**, with no confirmation or undo. | An admin can demote a colleague (or misclick) with one stray keyboard arrow press on a focused select. | Confirm role changes with a popover, or show an undo toast. Mark self-row controls disabled with an explanation. | Prevents an access-control accident. | **High** |
| M3 | **Password reset uses `window.prompt`.** It's plaintext, has no confirm field, no strength rules and no show/hide, and the native dialog isn't localised. | A security-sensitive action in the least controlled UI. | Use a modal with password + confirm, a generate button, a copy-to-clipboard option, and an "Ask user to change on next login" option. | Safer and clearer. | **High** |
| M4 | The SLA editor takes raw minutes (`4320`). | Users have to calculate 72h in their head. | Use an hours/minutes pair, or accept "72h". Show the humanised value next to the input. | Fewer errors. | **Medium** |
| M5 | The Rooms card is read-only and explains "Defined in config.yaml…". It takes half the width. | It uses prime space for something admins can't change. | Collapse it into a small "Configuration" summary, or a tab. | Focus on editable things. | **Low** |
| M6 | The Users table has no pagination, no sorting, no filter by role or status, and no "deactivate" action. | Gets hard to use beyond about 50 users. | Add a sortable table with role/team/status filters. | Scales. | **Medium** |

---

## D. SWOT analysis (design-focused)

**Strengths**
- Workflow logic is strong: role-scoped views, URL-persisted filters, inline "why is this blocked" hints, internal-note styling, @mention picker, reporter self-close.
- i18n is built in from day one: Hebrew RTL via `dir` plus logical CSS properties (`margin-inline-start`, `border-inline-start`, `inset-inline-start`).
- An accessibility baseline exists: `:focus-visible` ring, `prefers-reduced-motion`, labelled form controls, ARIA on progress bars and toggles.
- A tiny dependency surface (React, Router, Recharts, plain CSS) and a central token file make a systematic restyle cheap and low-risk.
- Copy is human and direct ("4 unassigned — no one is on these yet.", "Internal note — the reporter will not see this").

**Weaknesses**
- A generic Bootstrap-4 visual language with no identity. Emoji logo and three product names.
- No real design system: tokens are bypassed, there's no type or spacing scale, components are duplicated, and four button/link looks.
- Shipping rendering bugs: cascade order, clipped tables, unstyled task badges, mobile overflow, unreadable active nav.
- Contrast failures across badges, metric numbers, chart legends and navigation.
- Every list opens a new tab, rows aren't links, and staff actions are buried.

**Opportunities**
- Redesign the ticket detail as a **conversation timeline with a properties rail**, the single biggest efficiency gain for staff.
- A distinct, calm "operations console" identity (see E) at low cost, because tokens are already centralised.
- Mobile triage: staff on the floor or in the yard (the "ParkMaster/YardMaster" name suggests physical operations) would benefit from a phone-friendly ticket list and quick status change.
- Keyboard-first features for staff: `/` to search, `j/k` through tickets, `c` to comment.
- Data visualisation that agrees with the status system and adds period-over-period change.

**Threats**
- Visual bugs undermine trust in the data ("if the Sign out button is broken, are the SLA numbers right?").
- Accessibility exposure. Contrast and keyboard failures may conflict with organisational or public-sector accessibility requirements.
- Workarounds. If staff find the UI slow (new tabs, buried update panel), they triage in email or chat and the ticket data loses fidelity.
- Design debt compounds: each new category form or team adds more ad-hoc CSS without a system.

---

## E. Recommended design direction

**Mode:** Impeccable "Operate". The user's success is finishing a task quickly. Ambition should show as **precision and restraint**, not decoration.

### Design philosophy: "Quiet console"
A calm, light work surface where **only state carries colour**. Navy becomes the brand anchor (sidebar plus one accent), not a header on every box. Density suits staff who live in the app all day, with generous hit targets for occasional reporters. Every screen answers one question first: *what needs me now?*

### Color palette
Keep the navy heritage and retire the Bootstrap set. All text pairs meet 4.5:1 or better.

| Role | Token | Value | Notes |
|---|---|---|---|
| Canvas | `--bg` | `#F6F7F9` | Slightly cool neutral |
| Surface | `--surface` | `#FFFFFF` | Cards, tables |
| Surface-2 | `--surface-2` | `#F0F2F5` | Table header, hover |
| Border | `--border` | `#E3E6EB` | 1px hairlines replace heavy headers |
| Ink | `--text` | `#141A26` | Body |
| Ink-muted | `--text-muted` | `#5B6472` | 5.9:1 on white |
| Brand navy | `--brand` | `#0B2545` | Sidebar, logo, primary hover |
| Primary | `--primary` | `#1D4ED8` | Buttons, links, focus (white text 6.7:1) |
| Focus ring | `--ring` | `#1D4ED8` at 40% | Replace the red ring, which read as an error |
| Accent (brand spark) | `--accent` | `#D63A55` (darkened from today's `#E94560` for contrast) | Logo and *one* highlight per page only |

**Status tokens** (soft tint background and dark text, one map shared by badges, charts and timelines):

| Status | Background | Text |
|---|---|---|
| Open / Pending | `#E0EDFF` | `#1E3A8A` |
| In progress | `#FEF3C7` | `#78350F` |
| On hold | `#FCE7F3` | `#831843` |
| Resolved / Completed | `#DCFCE7` | `#14532D` |
| Closed / Cancelled | `#EEF0F3` | `#3F4652` |
| Priority high | dot `#DC2626` + text | — |
| Priority medium | dot `#D97706` + text | — |
| Priority low | dot `#64748B` + text | — |

The UI UX Pro Max design-system search for this product type returned "Minimalism & Swiss style" with a trust-blue primary (`#2563EB`) and a slate foreground. The palette above aligns with that, and keeps your navy as the identity carrier.

### Typography
- **Family:** **IBM Plex Sans + IBM Plex Sans Hebrew**. They're designed as a matched pair with consistent metrics in LTR and RTL, which suits an ops tool. **IBM Plex Mono** is for IDs. Self-host the WOFF2 files, since an intranet app shouldn't depend on Google Fonts. (Fallback alternative: Noto Sans + Noto Sans Hebrew, the UI UX Pro Max "Hebrew Modern" match.)
- **Scale (1.2, 16px base):** 12 / 13 / 14 / 16 / 20 / 24 / 30. Body 14px in dense tables and 16px in forms and comments.
- **Weights:** 400 body, 500 labels, 600 headings. Drop 800.
- **Uppercase:** only table column heads (11–12px, +0.04em). Badges and metric labels go sentence case.
- `font-variant-numeric: tabular-nums` on all numbers, IDs and dates. `text-wrap: balance` on page titles.

### Layout principles
- **4px spacing grid** (4, 8, 12, 16, 24, 32, 48). Page gutter 24px desktop, 16px phone.
- **One primary region per page.** Dashboard: KPI strip → "Needs attention" queue → secondary insights. Ticket: conversation (left, 2fr) + properties rail (right, 1fr, sticky).
- **Breakpoints:** ≥1280 full, 1024 (sidebar collapses to icons), 760 (sidebar → top bar + drawer; tables → cards), 390 minimum.
- Max content width of about 1440px. Forms keep a 720px column with a contextual help rail beside them on wide screens.

### Component design
- **Card:** white, 1px border, 12px radius, no shadow or a hairline shadow, and a light header (title + optional count + actions). Dark headers are retired.
- **Table:** sticky header, 44px rows, nowrap meta columns, a real `<a>` on the subject, row hover `--surface-2`, horizontal scroll container, card layout on phones.
- **Buttons:** one pair (Primary solid / Secondary outline) plus a Ghost for tertiary and a Danger variant. 36px height (40px on touch). Never underlined.
- **Badges:** soft-tint status pills (above). Priority as dot + label.
- **Filters:** search + 2–3 key selects inline, "More filters" popover, and active-filter chips with ×.
- **Feedback:** a toast region (`aria-live="polite"`), skeleton loaders, and inline field errors.
- **Icons:** one SVG set (Lucide, used by copying or inlining its SVGs, so no new runtime dependency is needed) for nav items, empty states and actions. The emoji logo is replaced by an SVG mark.

### Interaction patterns
- Rows and IDs are real links with normal tab behaviour, never forced `window.open`.
- Status, assignee and priority change inline in the ticket header, save on change, and offer an undo toast.
- The composer has a **Reply / Internal note** segmented control with a tinted internal mode.
- Destructive or privileged actions (delete comment, role change, password reset) use an in-app confirm popover or modal, never `window.confirm`/`prompt`.
- Keyboard: `/` focuses search, Enter opens the selected row, `Esc` closes popovers. A skip link comes first.
- Unsaved-changes guard on New ticket and New task.

### Animation and micro-interactions
Motion level "subtle" (UI UX Pro Max dial 2/10). All motion should be compositor-friendly (`transform`/`opacity`), 150–200ms, ease-out, and disabled under `prefers-reduced-motion` (already globally handled).
- Hover: rows tint, and buttons darken 1 step and press (`translateY(1px)`) on active.
- Toasts slide 8px and fade in. Exits are faster than entries (120ms).
- Status change: the badge cross-fades and the new timeline entry highlights briefly (a 600ms background flash).
- Skeleton shimmer on first load only. Refetches dim the existing content to 60%.
- Charts: keep the Recharts entry animation short (≤400ms), or disable it on refetch.

---

## F. Prioritized implementation roadmap

Complexity: **S** ≤ ½ day · **M** 1–3 days · **L** 1–2 weeks. Impact: ★ to ★★★.

### 1. Quick wins (about 1–2 days total)
| Item | Fixes | Complexity | Impact |
|---|---|---|---|
| Import `global.css` before `App` (or adopt `@layer`) | G1, M1 (Sign out, admin search, select sizing) | S | ★★★ |
| Readable active nav and section labels | G2 | S | ★★★ |
| `overflow-x:auto` wrapper on every table | T1 | S | ★★★ |
| Add task status badge styles | K1 | S | ★★ |
| `text-decoration:none` on `.btn` | G6 | S | ★★ |
| Define `--muted` (alias) | G7 | S | ★ |
| Fix "Assigned to me" mislabel in staff performance | D2 | S | ★★ |
| Show team display name, not id | V5 | S | ★ |
| `nowrap` on ID, date and badge columns | T3 | S | ★★ |
| Replace `'TBD'` guidance copy, and the `<title>` in index.html | N5, G4 | S | ★ |
| `aria-live` on notices, and localised ARIA labels | V9, G10 | S | ★★ |
| Add a skip link | G8 | S | ★ |

### 2. High-impact visual improvements (about 1–2 weeks)
| Item | Fixes | Complexity | Impact |
|---|---|---|---|
| New token set (palette, status map, type scale, spacing) in `global.css` | Color system, contrast | M | ★★★ |
| Light card headers. Retire navy header bars | G5 | S–M | ★★★ |
| Soft-tint status badges + priority dots | T5, contrast | S | ★★★ |
| Self-hosted IBM Plex Sans/Hebrew/Mono | Typography | S | ★★ |
| SVG logo mark + unified product name | G4, L1 | M | ★★ |
| Dashboard KPI strip (4–5 neutral numbers) | D1 | M | ★★★ |
| Charts: bars instead of pies, status-matched colours, readable legends | D4, A2 | M | ★★ |
| Responsive header with avatar menu, and a mobile drawer nav | G3 | M | ★★★ |

### 3. UX and workflow improvements (about 2–3 weeks)
| Item | Fixes | Complexity | Impact |
|---|---|---|---|
| Rows and IDs as real `<Link>`s. Remove forced new tabs and full-page `<a href>` reloads | D3, D6, K5 | S–M | ★★★ |
| **Ticket detail redesign:** header with status, assignee and priority inline, a conversation timeline (description + comments + activity), and a sticky properties rail | V1, V2, V4, V10 | L | ★★★ |
| Reply / Internal-note composer toggle | V3 | S | ★★★ |
| Filter bar: 3 visible + "More filters" + active chips. Remove the duplicate view toggle | T2 | M | ★★ |
| Server-side search + pagination | T4, M6 | M (needs API support) | ★★ |
| New-ticket field reorder, or a 2-step flow, with inline validation | N1, N2, N4 | M | ★★ |
| Task completion = composer with a required note | K3 | S | ★★ |
| Admin: confirm/undo role changes, password-reset modal | M2, M3 | M | ★★ |
| Basic-user dashboard focused on "Report a problem" and active tickets | U1 | M | ★★ |
| Skeleton loaders. Keep filters mounted during refetch | D7 | S | ★★ |
| Mobile ticket cards and a 2-column KPI grid | T1, D8 | M | ★★ |

### 4. Design system improvements (ongoing, about 1 week to establish)
| Item | Complexity | Impact |
|---|---|---|
| Extract shared components: `Card`, `DataTable`, `StatusBadge`, `PriorityLabel`, `FilterBar`, `Toast`, `ConfirmPopover`, `PageHeader`, `EmptyState` | M | ★★★ |
| Single status/priority map (badge, chart and timeline read the same source) | S | ★★ |
| Deduplicate CSS. Ban raw hex values outside `global.css`. Adopt `@layer` | S | ★★ |
| Move all inline `lang === 'he' ? …` strings and inline styles into `strings.js` and CSS | S | ★ |
| Document the system in `DESIGN.md` (tokens, components, do/don't) | S | ★★ |
| Translate activity-log action strings via i18n templates | M (touches API contract) | ★★ |

### 5. Advanced refinements
| Item | Complexity | Impact |
|---|---|---|
| Keyboard shortcuts (`/`, `j/k`, `c`, `a` assign-to-me) with a `?` cheat-sheet | M | ★★ |
| Saved views ("My open high-priority", "Unassigned this week") | M | ★★ |
| Live SLA countdown in the ticket header and list | M | ★★ |
| Drag-and-drop attachments with progress, and image thumbnails | M | ★ |
| Optional dark theme (tokens make it straightforward) | M | ★ |
| Period-over-period deltas and sparklines on KPIs. CSV export on Analysis | M | ★ |
| Hebrew/RTL visual QA pass with screenshots (not verified in this audit) | S | ★★ |

---

## Five highest-impact recommendations

1. **Fix the five shipping visual bugs this week.** Cascade order (invisible Sign out, broken admin search), unreadable active nav, clipped tables, unstyled task badges and mobile header overflow. That's about a day of work, and it's the difference between "looks broken" and "looks plain."
2. **Redesign the Ticket Detail page (redesign needed).** Turn it into a conversation timeline with a sticky properties rail, inline status, assignee and priority in the header, and a Reply/Internal-note composer. This is where staff spend most of their time, and today the key action is the furthest one down.
3. **Replace the visual system (redesign of the look and feel, not the IA).** Use the "Quiet console" direction: one token set, soft-tint status colours that pass contrast, a real type pairing for EN/HE, light card headers, one button pair and an SVG logo. Tokens are already centralised, so this is mostly CSS work with almost no component changes.
4. **Redesign the Dashboard (redesign needed) and the Tickets list (significant rework).** Dashboard: a 4–5 neutral KPI strip, a "needs attention" queue, then bar-chart insights. Tickets: real link rows, nowrap meta columns, 3 visible filters + "More filters" with chips, server search with pagination, and card layout on phones.
5. **Make every list and action behave natively and safely.** Real `<Link>` rows (no forced new tabs, no full reloads), keyboard reachability, `aria-live` toasts, in-app confirm and undo for role changes, comment deletion and password reset, and inline form validation.

**Pages needing redesign vs refinement:**

| Page | Verdict |
|---|---|
| Ticket detail | **Redesign** (structure and look) |
| Dashboard (staff) | **Redesign** (hierarchy and charts) |
| Tickets list | **Rework** (filters, table, responsive) |
| Login | **Visual refresh** (identity, background, logo) |
| New ticket | **Rework** (field order, guidance, validation) |
| Administration | **Rework** (safe actions, layout) |
| Tasks list / task detail / new task | **Refine** (badges, completion flow) |
| Analysis | **Refine** (chart types and colours) |
| Basic-user dashboard | **Refine** (refocus on "report a problem" and active tickets) |
