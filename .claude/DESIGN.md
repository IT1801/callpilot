# CallPilot Design Brief

Greenfield. Stack: Next.js (App Router), Tailwind CSS v4, shadcn/ui. Direction confirmed by the developer; do not re-interview.

## Product and Personality
AI voice-agent operations dashboard for "Nova Bank" (India). Users: agent supervisors, fraud analysts, admins.
Screens: live calls + per-stage latency (median, p95), escalation inbox + handover packet, call list/detail, campaigns, knowledge base, users/roles, sign-in, demo call (live transcript, OTP keypad, "calling as" selector), customer softphone, dev SMS outbox.

Personality: dense, calm, professional with a warm edge. First feeling: "in control".
- Linear: keyboard-first, crisp dense lists, command palette.
- Datadog: live panels, real-time status, latency charts.
- Intercom: warm, readable escalation inbox and handover packet.
- Warm neutrals (not cold grey), ink-coloured primary, one ember accent. No gradients, no glassmorphism, no purple.

## Fonts
Max two families plus a data mono. Load via `next/font/google`, expose as CSS variables.
| Role | Font | Use |
|---|---|---|
| Heading | Fraunces (opsz, weight 600) | Page titles, empty-state titles, sign-in only. Gives the warmth. |
| UI/body | IBM Plex Sans (400/500/600) | Everything else. Always `font-variant-numeric: tabular-nums` for numbers. |
| Data (exception) | IBM Plex Mono (400/500) | Call IDs, tool references, OTP keypad digits, timestamps in transcripts. |

Do not use Inter, Roboto, Arial or system-ui as the primary font (system fallback stack only).

## Type Scale (px / line-height / weight)
| Token | Size | Use |
|---|---|---|
| `text-2xs` | 11/16, 500, uppercase +0.04em | Column group labels, badge text (min size; never smaller) |
| `text-xs` | 12/16 | Metadata, captions, table secondary text |
| `text-sm` | 13/20 | Default for tables, lists, panels (dense UI base) |
| `text-base` | 14/22 | Body copy, transcript, form fields |
| `text-md` | 16/24, 600 | Panel and card titles |
| `text-lg` | 20/28 | Section headings (Fraunces 600) |
| `text-xl` | 24/30 | Page titles (Fraunces 600) |
| `text-metric` | 30/34, 600, tabular | Headline KPIs (live call count, p95) |

Body prose capped at 75ch. Weights: 400 body, 500 labels, 600 titles. No 700+ outside `text-metric`.

## Design Tokens
Defined once in `app/globals.css`. Light is `:root`, dark is `.dark` (class strategy, set by theme toggle). Components never use raw hex or Tailwind palette colours (no `bg-red-500`); only token utilities.

```css
@import "tailwindcss";
@custom-variant dark (&:is(.dark *));

:root {
  /* surfaces */
  --background: #FAF8F5;        /* app canvas, warm paper */
  --surface: #FFFFFF;           /* cards, panels, table */
  --surface-2: #F3F0EB;         /* zebra/hover, inset areas, customer bubble */
  --surface-3: #E9E4DC;         /* pressed, selected row base */
  --border: #E3DED6;
  --border-strong: #CFC8BD;
  /* text */
  --foreground: #1C1917;        /* 16.5:1 on background */
  --muted-foreground: #57534E;  /* 7.2:1 on background, 6.6:1 on surface-2 */
  /* brand roles */
  --primary: #243247;           /* ink; primary buttons */
  --primary-foreground: #FFFFFF;
  --accent: #B4441F;            /* ember; selection marker, links, unread dot */
  --accent-foreground: #FFFFFF; /* 5.5:1 */
  --ring: #243247;
  /* semantic statuses (text/icon colour; backgrounds are 10% tints, see below) */
  --status-live: #0E7490;       /* 5.4:1 on white */
  --status-success: #15803D;    /* 5.0:1 */
  --status-warning: #92400E;    /* 7.1:1 (tint bg: #FEF3C7 family) */
  --status-danger: #B91C1C;     /* 6.5:1 */
  --status-urgent: #BE185D;     /* 5.9:1 */
  --status-info: #1D4ED8;       /* 6.7:1 */
  /* verification tiers */
  --tier-t0: #475569;           /* unverified, 7.5:1 */
  --tier-t1: #1D4ED8;           /* partially verified */
  --tier-t2: #0F766E;           /* fully verified, 5.5:1 */
  /* chart stages (Okabe-Ito derived; always paired with direct labels) */
  --chart-asr: #0072B2;  --chart-llm: #D55E00;  --chart-tts: #009E73;
  --chart-tool: #CC79A7; --chart-net: #7A6F00;  --chart-slo: #B91C1C;
  /* shape + elevation */
  --radius: 0.375rem;
  --shadow-pop: 0 8px 24px rgb(28 25 23 / 0.12), 0 0 0 1px var(--border);
}

.dark {
  --background: #12110F;   --surface: #1B1917;   --surface-2: #25221F;  --surface-3: #302C28;
  --border: #36322D;       --border-strong: #4A453F;
  --foreground: #F3EFE8;   /* 15.8:1 on surface */
  --muted-foreground: #A8A096; /* 6.9:1 on surface */
  --primary: #EDE8DE;      --primary-foreground: #1B1917;
  --accent: #F08A5D;       --accent-foreground: #1B1917;  /* 7.6:1 */
  --ring: #EDE8DE;
  --status-live: #22D3EE;  --status-success: #4ADE80; --status-warning: #FBBF24;
  --status-danger: #F87171; --status-urgent: #F472B6;  --status-info: #60A5FA;
  --tier-t0: #A8B0BC;      --tier-t1: #60A5FA;         --tier-t2: #2DD4BF;
  --chart-asr: #56B4E9; --chart-llm: #E69F00; --chart-tts: #34D399;
  --chart-tool: #E0A3C6; --chart-net: #D8CB4A; --chart-slo: #F87171;
  --shadow-pop: 0 8px 24px rgb(0 0 0 / 0.5), 0 0 0 1px var(--border-strong);
}

@theme inline {
  --color-background: var(--background);  --color-surface: var(--surface);
  --color-surface-2: var(--surface-2);    --color-surface-3: var(--surface-3);
  --color-border: var(--border);          --color-foreground: var(--foreground);
  --color-muted-foreground: var(--muted-foreground);
  --color-primary: var(--primary);        --color-primary-foreground: var(--primary-foreground);
  --color-accent: var(--accent);          --color-ring: var(--ring);
  --color-live: var(--status-live);       --color-success: var(--status-success);
  --color-warning: var(--status-warning); --color-danger: var(--status-danger);
  --color-urgent: var(--status-urgent);   --color-info: var(--status-info);
  --color-t0: var(--tier-t0); --color-t1: var(--tier-t1); --color-t2: var(--tier-t2);
  --radius-sm: 4px; --radius-md: 6px; --radius-lg: 8px; --radius-xl: 12px;
  --font-heading: var(--font-fraunces); --font-sans: var(--font-plex-sans); --font-mono: var(--font-plex-mono);
}
```

shadcn mapping: map `--card`, `--popover` to `--surface`; `--muted` to `--surface-2`; `--destructive` to `--status-danger`; `--input` to `--border-strong`. Keep shadcn variable names so generated components work unmodified.

Status tint (badge/row background): `color-mix(in oklab, var(--status-X) 10%, var(--surface))`. Text stays `var(--status-X)`. Verify any new status/tint pair at 4.5:1 in both themes before shipping.

Colour distribution: roughly 60% background/surface, 30% surface-2/borders/text, 10% primary, accent and status. Status colours appear only on status elements, never as decoration.

## Theme Toggle
- Three options in a menu: Light / Dark / System. Default System.
- Persist per user: save to the user profile (`theme` field) and mirror in a cookie so the server renders the right class (no flash). Use `next-themes` with `attribute="class"` and `disableTransitionOnChange`.
- Both themes must pass WCAG AA. Check every new token pair in both.

## Spacing and Density
- Base unit 4px. Scale: 4, 8, 12, 16, 20, 24, 32, 48, 64 (Tailwind `1,2,3,4,5,6,8,12,16`). No arbitrary values like `p-[13px]`.
- Density default is Compact. Optional Comfortable toggle in user settings via `data-density` on `<html>`.
| Element | Compact | Comfortable |
|---|---|---|
| Table row | 32px | 40px |
| Table cell padding | 4px 12px | 8px 12px |
| Input / button (default) | 32px | 36px |
| Panel padding | 12px | 16px |
| Gap between panels | 12px | 16px |
- Group related items with 4 to 8px, separate sections with 24 to 32px.
- Layout: left nav rail 224px (collapsible to 56px icon rail), top bar 48px, content max-width 1600px for dashboards, 1100px for forms and settings, 720px for sign-in. 12-column grid, 12/16px gutters.
- Breakpoints: 375, 768, 1024, 1440. Operator screens are desktop-first; demo call and softphone are mobile-first (single column, 375px minimum).
- Hit targets: desktop dense controls are at least 32px high with 8px between neighbours (WCAG 2.2 AA minimum is 24px). Softphone, demo call, keypad, and any touch-first layout use 44px minimum (keypad 56px).

## Radius and Elevation
- Radius: 4px badges/inputs/chips, 6px buttons, 8px cards/panels/table container, 12px dialogs/sheets/command palette, full for dots/avatars/pulse. One shape language: soft-rectangular, never pill buttons.
- Elevation is flat. Structure comes from 1px borders and surface steps, not shadows. `--shadow-pop` only on popovers, menus, dialogs, command palette, toasts. No shadow on cards or table rows.

## Status Language
Colour is never the only signal. Every status = colour + icon (lucide, 14px) + text label.
| Status | Icon | Label | Notes |
|---|---|---|---|
| live | `radio` (with pulse dot) | LIVE | cyan; shows elapsed mm:ss |
| T0 | `shield-off` | T0 Unverified | slate |
| T1 | `shield-half` or `shield-alert` | T1 Basic | blue |
| T2 | `shield-check` | T2 Verified | teal |
| urgent | `siren` | URGENT | rose; escalation priority |
| success | `circle-check` | Completed / Resolved | green |
| warning | `triangle-alert` | Attention / Degraded | amber |
| danger | `octagon-x` | Failed / Breached | red; also used for p95 over SLO |
| info | `info` | Info | blue |
Tier badges always show the code ("T2") so it survives greyscale and colour-blindness.

## Component Patterns
Build on shadcn primitives; extend through variants (`cva`), never fork styles inline.

### Data table
- Sticky header (`surface-2`, `text-2xs` uppercase labels), 1px row dividers, no zebra by default, hover row `surface-2`, selected row `surface-3` plus 2px `--accent` left marker.
- Numeric columns right-aligned and tabular. Text left-aligned. Truncate with ellipsis plus tooltip, never wrap in dense mode.
- Sortable headers expose `aria-sort` and show an arrow icon. Filters live in a toolbar above (filter chips, saved views).
- Row actions appear on hover and on keyboard focus (never hover only). Whole-row open via Enter.
- Virtualise beyond 100 rows. Live-updating tables keep scroll position, and new rows insert at top with a "N new" pill if the user has scrolled.
- Mobile (below 768px): collapse to a stacked list of cards, not a horizontally scrolling table.

### Status badge
Height 20px, padding 0 6px, radius 4px, `text-2xs` 500, 12px icon, 4px gap, tinted background, 1px border at 25% of the status colour. Never icon-only unless a tooltip and `aria-label` exist.

### Live pulse
- 8px solid dot in `--status-live`, plus a ring pseudo-element: `scale 1 to 2.4`, opacity `0.5 to 0`, 1.6s ease-out infinite. Always next to the text "LIVE" and the elapsed timer.
- Incoming escalation: the new inbox row slides in over 200ms, gets a 2s background flash in the urgent tint, then settles. Announce via a polite `aria-live` region ("New urgent escalation from <customer>").
- These are the only animations in the product, plus standard 150ms hover/focus colour transitions.
- `@media (prefers-reduced-motion: reduce)`: no ring animation (static dot with a static 2px outline ring), no slide, no flash. Show a static "NEW" badge on incoming escalations until viewed.

### Inbox card (escalations; Intercom-warm)
- 72px min height, 12px padding, 8px radius, 3px left bar in the urgency colour plus urgency icon and label so the bar is never the sole signal.
- Row 1: customer name (500), tier badge, wait time ("Waiting 02:14") right-aligned. Row 2: AI-written reason, one line, `muted-foreground`. Row 3: topic chip, amount at risk (₹), assigned-to or "Unassigned".
- Unread: 6px `--accent` dot plus name in 600. Selected: `surface-3` and accent left marker. Sorted by urgency, then wait time.
- Two-pane layout: list 360px, detail pane fills the rest (handover packet).

### Handover packet layout
Readable, generous (the one place that is less dense): 16px padding, `text-base`, 720px max reading column.
1. Header: customer, masked account (`XXXX 4821`), tier badge, urgency badge, wait time, reason.
2. "AI summary": 2 to 3 sentences, `surface-2` block, labelled "Written by CallPilot AI".
3. Verification timeline: vertical steps with tier badge, method, result, IST time.
4. What the agent tried / tool actions: list with reference IDs in mono, amount in ₹, outcome badge.
5. Transcript excerpt: last 6 turns, "Open full transcript" link.
6. Suggested next step: one sentence.
Sticky footer bar (surface, top border): primary `Accept and take over` (A), secondary `Reassign`, ghost `Dismiss`. Taking over shows a confirm toast with Undo for 8 seconds. Never hide the primary action.

### Transcript bubbles
- Every bubble has a visible speaker label and icon (Customer, CallPilot AI, Supervisor), not colour alone.
- Customer: left, `surface-2`. AI agent: left, `surface` with 1px border. Supervisor: right, `primary` tint with accent border. Radius 8px (2px on the corner nearest the speaker label). Max width 80%.
- Header line: label (500, `text-xs`) and offset timestamp `00:42` (mono, muted). Body `text-base`.
- Tool actions render inline as compact cards: icon, action name, reference `REF-…` (mono, copy button), result badge.
- Sensitive data: OTP and card digits are masked (`••••`) in stored transcripts. Interim live text is muted with a trailing `…` and replaced when final. Auto-scroll sticks to bottom unless the user scrolls up, then show a "Jump to live" button. Transcript container is `role="log"` with `aria-live="off"`.

### Latency chart conventions (Datadog-like)
- Per-stage panel (ASR, LLM, TTS, tool, network, total). Each stage shows median and p95 as numbers (`text-metric` for total, tabular) and in the chart.
- Median = solid line (2px). p95 = dashed line (1.5px) with hollow markers. Stage identity comes from direct end-of-line labels and distinct marker shapes, not colour alone.
- SLO threshold: horizontal dashed `--chart-slo` line with a label ("SLO 800 ms"). Values above SLO get a `danger` badge and `octagon-x` icon in the table.
- Y axis in ms, starts at 0, 4 to 5 gridlines at `border` colour. X axis in IST ("14:32"), 5-min default window, switcher 15m/1h/24h. Hover shows a crosshair and a tooltip listing all stages.
- Every chart has a "View as table" toggle and `aria-label` summary. Live charts append points with no animation (no easing) and freeze on hover. A "Last updated 14:32:05 IST" stamp shows data freshness, and a stale state appears after 15s without data.
- Use Recharts (via shadcn charts) or visx; no 3D, no area gradients, no donut for latency.

### Keypad (demo call, OTP)
- 3x4 grid (1-9, `*`, 0, `#`), keys 56x56px, 8px gap, radius 8px, `surface-2`, mono 20px digit with sub-letters muted. Pressed state `surface-3` and scale 0.98 (no animation under reduced motion).
- Each key is a `<button>` with `aria-label="Digit 5"`. Physical number keys work when the keypad region has focus. Backspace removes, Enter submits.
- OTP display: 6 boxes, one per digit, masked after 1s, `aria-live="polite"` announces "3 of 6 digits entered". Never write the OTP to logs or the transcript.
- Show a "DTMF sent" status line (icon + text) after each submission.

### Demo call, softphone and SMS outbox
- "Calling as" selector: shadcn Select showing customer name, masked number and tier badge. Changing mid-call is blocked with a visible reason.
- Softphone ringing: pulsing ring around the answer button (reduced motion: static ring plus the text "Incoming call"). Answer (success) and Decline (danger) buttons are labelled with icon and text and are at least 56px.
- SMS outbox: monospaced message body, IST timestamp, "Dev only" badge (warning) at the top so it is never mistaken for production.

### Empty, loading, error states
- Empty: 24px line icon in `muted-foreground`, Fraunces title (`text-lg`), one sentence saying what will appear here, and one primary action (for example "Upload a CSV"). Left-aligned inside the panel, not a centred illustration.
- Loading: skeleton rows matching real row heights (static `surface-2`, no shimmer; a 1.2s opacity pulse is allowed only when reduced motion is off). Panels keep their size to avoid layout shift. After 10s show "Taking longer than usual" plus Retry.
- Error: inline in the affected panel, `danger` icon + plain message ("Couldn't load live calls") + cause if known + Retry button + request ID in mono. Other panels keep working. Form errors sit under the field with an icon, linked by `aria-describedby`.
- Disconnected realtime: top-bar banner "Live updates paused. Reconnecting..." (warning, icon + text), with a manual "Reconnect" button.

### Forms, campaigns, knowledge base, users
- CSV upload: dropzone with a visible Browse button (keyboard accessible), file name and row count preview, inline row-level validation errors.
- Campaign progress: determinate bar with numeric "4,820 / 12,000" and outcome counts as labelled badges (Connected, No answer, Failed, Opted out).
- Roles shown as text badges (Admin, Supervisor, Fraud analyst). Destructive actions (remove user, delete document) need a confirm dialog naming the target.

## Formatting Rules
- Currency: `new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 })` gives `₹1,50,000`. Use 2 decimals only where paise matter. Never use `$`, `K`, `M`. For large figures use "₹1.5 lakh" or "₹2.3 crore" only in KPI tiles, with the full amount in the tooltip.
- Time: always IST via `timeZone: "Asia/Kolkata"`, 24h `HH:mm:ss`; date format `16 Dec 2026`. Append "IST" in headers and detail views, not in every table cell. Relative times ("2 min ago") carry the absolute time in a tooltip.
- Durations `mm:ss` (or `h:mm:ss`). Latency `412 ms`; above 1000 ms use `1.2 s`.
- Phone numbers: `+91 98765 43210`; masked as `+91 ••••• 43210`.
- Put all formatters in one `lib/format.ts`. Don't format inline in components.

## Keyboard Shortcuts and Focus
| Keys | Action |
|---|---|
| Cmd/Ctrl+K | Command palette (go to, search calls/customers, actions) |
| J / K | Next / previous row in any list or table |
| Enter | Open selected row; Esc closes the detail or dialog |
| A | Accept and take over (escalation selected) |
| X | Select row (bulk) |
| / | Focus the search/filter input |
| G then C / E / L | Go to Calls / Escalations / Live |
| [ and ] | Collapse nav rail / detail pane |
| ? | Show the shortcuts dialog |
- Single-key shortcuts are disabled while focus is in an input, textarea, select, or contenteditable, and in dialogs except Esc.
- Destructive or irreversible actions never run on a single key without confirm or Undo.
- Every shortcut is discoverable: shown in tooltips and menu items (`kbd` chips) and in the `?` dialog. Provide a visible button for each (shortcuts never replace UI).
- Command palette: shadcn `Command` in a dialog, 12px radius, 560px wide, grouped results, recent items first, fully usable with arrow keys.
- Focus: `:focus-visible` shows a 2px `--ring` outline with 2px offset on every interactive element, including table rows, cards, and keypad keys. Never `outline: none` without replacement. Ring must have 3:1 against adjacent colours in both themes. Focus order follows visual order. Modals trap focus and restore it on close. Provide a skip link ("Skip to main content").
- J/K moves a roving focus (`tabindex` management), and the selected row scrolls into view.

## Accessibility Checklist
- [ ] Text contrast 4.5:1 (3:1 for 18px+ or 14px bold), UI components and focus rings 3:1, in both light and dark
- [ ] Status never relies on colour alone: icon and label on every badge, chart series labelled directly, tier code visible
- [ ] Semantic landmarks: `header`, `nav`, `main`, `aside`; one `h1` per page; tables use `th scope`
- [ ] Fully keyboard operable, including charts (table view), keypad, command palette, and transcript
- [ ] Live regions: `aria-live="polite"` for incoming escalations and call-state changes; transcript and charts `aria-live="off"`
- [ ] `prefers-reduced-motion` disables the pulse, slide, flash, and skeleton animation; static equivalents exist
- [ ] Icon-only buttons have `aria-label` and a tooltip; decorative icons `aria-hidden`
- [ ] Recording player: labelled play/pause, seek slider with `aria-valuetext` ("01:12 of 04:30"), speed control, keyboard (Space, arrows)
- [ ] Touch targets at least 44px on softphone, demo call, and mobile; at least 32px (never under 24px) in dense desktop UI
- [ ] Layout holds at 375, 768, 1024, 1440 with no horizontal page scroll; zoom to 200% without loss of content
- [ ] Forms have visible labels, errors tied with `aria-describedby`, and are not colour-only
- [ ] Theme choice persists and first paint has no flash of the wrong theme
- [ ] Sensitive data (OTP, full account numbers) masked in the UI and excluded from logs

## Banned Anti-Patterns
- Colour as the only status signal; red/green pairs with no label or icon
- Inter/Roboto/Arial as primary font; more than two families plus the mono
- Purple or blue-to-purple gradients, glassmorphism, glow effects, neon dashboards
- Raw hex, `bg-red-500`-style palette classes, or arbitrary pixel values in components
- Shadows on cards or rows; pill buttons; mixing radii within one component
- Decorative or looping animation. Motion is only for live state (live pulse, incoming escalation)
- Hover-only controls with no keyboard or focus equivalent; removing focus outlines
- Centred hero-style empty states, stock illustrations, emoji as UI icons
- Hardcoded `$`, Western digit grouping (`150,000`), or local-timezone timestamps
- Modals for non-blocking tasks; full-page spinners (use skeletons); toasts as the only error report
- Single-key shortcuts that fire while typing, or that trigger destructive actions without confirm/Undo
- Showing an "AI" label as sparkle decoration; label AI-authored content in plain text ("Written by CallPilot AI")
- Truncating amounts, IDs, or references without a way to read and copy the full value

Default values for the greenfield direction are confirmed by the developer; review hex values with a contrast checker before final implementation.

[ ] Reviewed
