---
name: Rienda
description: A private coding agent on your own GPU, drawn as a quiet night workbench in ink and paper with one Arctic blue accent.
colors:
  primary: "#52D2F5"
  primary-hover: "#7AE0FA"
  primary-deep: "#1D84A8"
  brand-deep: "#0A2B39"
  primary-text-light: "#156A89"
  primary-bright: "#9BE9FF"
  on-primary: "#04080A"
  hover-wash: "rgba(82,210,245,.10)"
  press-wash: "rgba(82,210,245,.16)"
  selected-wash: "rgba(82,210,245,.15)"
  ink: "#04080A"
  page-dark: "#05080A"
  paper: "#F4F6F8"
  panel: "#0E1418"
  surface: "#090E11"
  raised: "#141C21"
  surface-hover: "#192329"
  sunken: "#020405"
  chip: "#151E24"
  fill: "rgba(148,218,242,.06)"
  fill-strong: "rgba(148,218,242,.18)"
  line: "rgba(148,218,242,.14)"
  line-ui: "#566C78"
  text-hi: "#F5FAFC"
  text: "#E2ECF0"
  text-2: "#A1B3BC"
  text-3: "#7A8F9A"
  ok: "#66BD62"
  warn: "#D9A441"
  bad: "#E06666"
  bad-tint: "rgba(224,102,102,.15)"
  bad-text: "#F29C9C"
  sand: "#D5BE4D"
  rose: "#D54D7B"
  code-bg: "#0C1216"
  code-fg: "#DCE6EC"
typography:
  title:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 600
    lineHeight: 1.3
  headline:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 600
    lineHeight: 1.3
  body:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
  read:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.7
  control:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 500
    lineHeight: 1
  label:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 500
    lineHeight: 1.3
  data:
    fontFamily: "IBM Plex Mono, ui-monospace, monospace"
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.3
rounded:
  xs: "3px"
  sm: "4.5px"
  md: "6px"
  lg: "9px"
  xl: "12px"
  pill: "999px"
spacing:
  s-1: "4px"
  s-1h: "6px"
  s-2: "8px"
  pad-row: "10px"
  s-3: "12px"
  s-4: "16px"
  s-5: "20px"
  s-6: "24px"
  s-8: "32px"
  s-12: "48px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.control}"
    rounded: "{rounded.md}"
    height: "32px"
    padding: "0 12px"
  button-primary-small:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.control}"
    rounded: "{rounded.sm}"
    height: "28px"
    padding: "0 8px"
  button-primary-disabled:
    backgroundColor: "{colors.fill-strong}"
    textColor: "{colors.text-3}"
  button-text:
    textColor: "{colors.text-2}"
    typography: "{typography.control}"
    rounded: "{rounded.md}"
    height: "32px"
    padding: "0 12px"
  button-text-hover:
    backgroundColor: "{colors.hover-wash}"
    textColor: "{colors.text-hi}"
  button-text-pressed:
    backgroundColor: "{colors.press-wash}"
  button-stop:
    backgroundColor: "{colors.bad-tint}"
    textColor: "{colors.bad-text}"
    typography: "{typography.control}"
    rounded: "{rounded.md}"
    height: "32px"
  icon-button:
    textColor: "{colors.text-3}"
    rounded: "{rounded.sm}"
    size: "28px"
  icon-button-hover:
    textColor: "{colors.text-hi}"
  row-item:
    textColor: "{colors.text-2}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    height: "32px"
    padding: "0 10px"
  row-item-hover:
    backgroundColor: "{colors.hover-wash}"
    textColor: "{colors.text-hi}"
  row-item-selected:
    backgroundColor: "{colors.selected-wash}"
    textColor: "{colors.text-hi}"
  input-field:
    backgroundColor: "{colors.page-dark}"
    textColor: "{colors.text}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    height: "32px"
  panel-card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.lg}"
  menu:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.text-2}"
    rounded: "{rounded.lg}"
    padding: "4px"
  tabs:
    backgroundColor: "{colors.sunken}"
    textColor: "{colors.text-3}"
    typography: "{typography.label}"
    rounded: "{rounded.lg}"
  switch-off:
    backgroundColor: "{colors.fill-strong}"
    rounded: "{rounded.pill}"
    width: "36px"
    height: "20px"
  switch-on:
    backgroundColor: "{colors.primary}"
    rounded: "{rounded.pill}"
    width: "36px"
    height: "20px"
  pill:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.text-hi}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    height: "20px"
    padding: "0 8px"
  code-surface:
    backgroundColor: "{colors.code-bg}"
    textColor: "{colors.code-fg}"
    typography: "{typography.data}"
    rounded: "{rounded.md}"
---

# Design System: Rienda

## Overview

**Creative North Star: "The Night Workbench"**

Rienda is a coding agent that runs on your own machine, and its interface should feel like the bench it works at: exact, quiet, a little mechanical. Terminal logs, instrument readouts, one status LED. The product is the work (answers, diffs, tool calls, what the model is doing right now), so the chrome steps back. A control is text or an icon whose colour does the work; a background is earned only by the one primary action, a selection, a field, or something floating over content. Content and live state carry the colour.

The identity is "Arctic Ice": two neutrals, ink (#0B0B0C) and paper (#F4F6F8), flipped per theme, carry about 90% of every screen, and a single Arctic blue (#4DB6D6) is the other roughly 10%. It is an app UI (the surface is Operate): density is steady, rows are 32px, reading text is 14px, and nothing decorates. Fonts are IBM Plex Sans for the interface and IBM Plex Mono for data. Motion is CSS and view transitions with one spring, and it only ever confirms a change or marks something live.

The system is deliberately small: few variants, shared components driven by props, and every colour, size, space, radius and duration a token. A new surface is built from the existing parts; it does not get its own style.

**Key Characteristics:**
- Monotone ink and paper, with one Arctic accent used on a short list of things.
- Four type sizes only: 12, 14, 16, 20 (never 13).
- Text buttons everywhere; the Primary is the only filled button (Stop is the one tinted exception).
- One selection pattern: accent tint plus a 2px bar.
- Depth from surface steps and hairlines, not shadows.
- Everything is a token; a lint fails on a colour literal, a size, a space, a radius or a duration that is not one.

## Colors

A near-black and near-white pair with one cold blue, plus a plain green, amber and red for status. The values below are the dark theme (the default); the light theme redefines every token and the full two-theme table is at the end of this section.

### Primary
- **Arctic Cyan** (`#52D2F5` dark / `#4DB6D6` light): the accent (`H ≈ 219° OKLCH`). A fill (the Primary button with `--on-accent` `#04080A`, the switch's on track, the selection wash `--accent-s`) and, in dark, the focus ring and links. Hover brightens cleanly to `--accent-hover` (`#7AE0FA` dark / `#5EC2E0` light). In light the accent as text is **Deep Arctic** (`#156A89`), and the light focus ring is `#1E7EA0`.
- **Deep Arctic Atmosphere** (`--brand-deep` `#0A2B39` dark / `#D9EFF7` light): deep tinted anchor for the single restrained stage top ambient radial (`--ambient-hero`), neutral badges/pills, and meter tracks (`--track-deep`).
- **Arctic Wash** (`--hover` and `--press`, 10% and 16% of the accent): the hover and press fill of every Text button and row. The only tinted fill that is not a selection.

### Neutral
- **Obsidian Ink** (`#05080A` dark page, `#04080A` on-accent ink): abyssal near-black tinted subtly into the Arctic Cyan hue (`H ≈ 224–236° OKLCH`, `C = 0.008–0.018`), eliminating untinted violet-grey mud.
- **Paper** (`#F4F6F8`): the light page.
- **Surface ladder** (dark: `--sunken` `#020405`, `--bg` `#05080A`, `--surface` `#090E11`, `--panel` / `--card` `#0E1418`, `--raised` `#141C21`, `--surface-hover` `#192329`; light: paper, `#FFFFFF`, `#E8EBEF`, `#FFFFFF`, `#E8EBEF`, with `--card` mapped to `--surface` `#FFFFFF`): the sidebar and rail sit on `--bg`; the chat is a floating stage card on `--surface` (dark) or `--raised` (light); `--card` (`--panel` in dark, `--surface` in light) elevates Settings and rail panels cleanly above the stage; `--raised` lifts the composer and menus; `--sunken` holds wells (search, terminal, tab track).
- **Four tinted text roles**: `--t-hi` titles and the active item (`#F5FAFC`), `--t` body (`#E2ECF0`), `--t-2` controls at rest and secondary text (`#A1B3BC`), `--t-3` meta, placeholders and icons (`#7A8F9A`, ≥ 5.1:1 on `--raised`). These are the only text colours.
- **Optical Hairlines & Specular Bevels**: 1px arctic-tinted hairlines (`--line` 14%, `--line2` 9%, `--line3` 5%, `--edge` 16%, `--edge-hi` 32% on hover/focus) paired with top specular highlights (`--specular` `rgba(255,255,255,.09)` via `--elev-*` tokens) on cards, panels, composer, menus and dialogs. `--line-ui` (`#566C78` dark, `#80868F` light) stays ≥ 3.1:1 against every input surface in both themes.

### Status and data
- **Status** is its own green, amber and red: `--ok` #66BD62 (dark; yellower than the Arctic blue so done and selected never blur), `--warn` #D9A441, `--bad` #E06666. They are fills, LEDs and icons. Status text always takes the `-t` variant (`--ok-t`, `--warn-t`, `--bad-t`); the plain ones miss 4.5:1 as text on light. Success is green, never the accent.
- **Sand** (#D5BE4D) and **Rose** (#D54D7B) are data series only (the context meter's Tool results and Agent), never status and never decoration.
- **Code** uses VS Code Dark+ and Light+ syntax hues on an obsidian-calibrated code well (`--code-bg` `#0C1216`, `--code-fg` `#DCE6EC` dark; `#FFFFFF` / `#000000` light) so a code block reads crisply as code inside the night workbench. Inline code is never coloured: it sits on its own chip (`--chip` `#151E24` dark, `#ECEEF1` light) in body text colour.

### Named Rules
**The One Voice Rule.** The Arctic accent is about 10% of any screen and appears only on: the Primary fill, the focus ring, links, the selected row, the switch's on track, the text selection, and the hover and press washes. It is never a border, chrome text, a spinner, a check, a tag, a status or a data series.

**The Status Is Not The Accent Rule.** Running, success and added lines are green; warnings amber; errors and deletions red. A warning is an icon plus text, never a tinted card. A setting still to be made is a neutral note, never error red.

**The Live LED Rule.** One steady 6px green dot (`--ok`) means live: a model running, SearXNG up, a chat answering. It never pulses. Loading and approval-waiting dots blink. An idle dot is `--t-3`, 3:1 or better on its panel.

**The Contrast Floor Rule.** Text is 4.5:1 and a control's edge or a state mark is 3:1 against what it sits on, in both themes. `prefers-contrast: more` turns hairlines into the control line, `--t-3` into `--t-2`, doubles the fills and thickens the focus ring to 3px. `forced-colors: active` gives the selected row, sliding pill, switch, meter and resizer an outline or border in system colours. One exception (composer edge, current owner preference — discuss changes and tradeoffs before altering): the composer's edge (`--edge`, `--edge-hi`) is about 1.3:1 at rest in light and 1.4:1 in dark, 1.7:1 and 1.9:1 on hover and focus, because a 1px line at 3:1 looks thick and blurry on its corners. The caret shows its focus, and `prefers-contrast: more` gives it the control line back.

### Token table

Generated by `npm run tokens` in `web/` from the `:root` blocks of `web/src/style.css`; edit the CSS, not this table. A dot means the dark value applies to both themes. `prefers-contrast: more` overrides `--line*`, `--edge*`, `--t-3` and the fills.

<!-- tokens:start -->
| Token | Dark (or the only value) | Light |
|---|---|---|
| `--bg` | `#05080A` | `#F4F6F8` |
| `--surface` | `#090E11` | `#FFFFFF` |
| `--panel` | `#0E1418` | `#E8EBEF` |
| `--raised` | `#141C21` | `#FFFFFF` |
| `--surface-hover` | `#192329` | `#EEF2F5` |
| `--sunken` | `#020405` | `#E8EBEF` |
| `--card` | `var(--panel)` | `var(--surface)` |
| `--fill` | `rgba(148,218,242,.06)` | `rgba(11,11,12,.05)` |
| `--fill-2` | `rgba(148,218,242,.11)` | `rgba(11,11,12,.08)` |
| `--fill-3` | `rgba(148,218,242,.18)` | `rgba(11,11,12,.16)` |
| `--hover` | `rgba(82,210,245,.10)` | `rgba(30,126,160,.08)` |
| `--press` | `rgba(82,210,245,.16)` | `rgba(30,126,160,.14)` |
| `--line` | `rgba(148,218,242,.14)` | `rgba(11,11,12,.11)` |
| `--line2` | `rgba(148,218,242,.09)` | `rgba(11,11,12,.075)` |
| `--line3` | `rgba(148,218,242,.05)` | `rgba(11,11,12,.05)` |
| `--line-ui` | `#566C78` | `#80868F` |
| `--edge` | `rgba(148,218,242,.16)` | `rgba(11,11,12,.12)` |
| `--edge-hi` | `rgba(148,218,242,.32)` | `rgba(11,11,12,.24)` |
| `--ink` | `#E2ECF0` | `#1C1D20` |
| `--t-hi` | `#F5FAFC` | `#0B0B0C` |
| `--t-2` | `#A1B3BC` | `#3D3F45` |
| `--t-3` | `#7A8F9A` | `#5F636B` |
| `--link` | `#52D2F5` | `#156A89` |
| `--link-hi` | `#9BE9FF` | `#104E6F` |
| `--brand-deep` | `#0A2B39` | `#D9EFF7` |
| `--accent` | `#52D2F5` | `#4DB6D6` |
| `--accent-hover` | `#7AE0FA` | `#5EC2E0` |
| `--on-accent` | `#04080A` | `#0B0B0C` |
| `--accent-t` | `#52D2F5` | `#156A89` |
| `--accent-2` | `#1D84A8` | `#1E7EA0` |
| `--accent-s` | `rgba(82,210,245,.15)` | `rgba(77,182,214,.14)` |
| `--ring` | `var(--accent)` | `var(--accent-2)` |
| `--bubble` | `var(--bg)` | `var(--bg)` |
| `--stage` | `var(--surface)` | `var(--raised)` |
| `--track-deep` | `color-mix(in srgb,var(--brand-deep) 45%,var(--sunken))` | `var(--sunken)` |
| `--ok` | `#66BD62` | `#2E8A57` |
| `--warn` | `#D9A441` | `#B07410` |
| `--bad` | `#E06666` | `#C83E3E` |
| `--sand` | `#D5BE4D` | `#A08A1F` |
| `--rose` | `#D54D7B` | `#A01F4A` |
| `--add` | `#8FC47C` | `#4B8038` |
| `--del` | `#F08080` | `#D43C3C` |
| `--ok-t` | `#8ED3A6` | `#1F6B41` |
| `--warn-t` | `#EAC27A` | `#85560B` |
| `--bad-t` | `#F29C9C` | `#A12F2F` |
| `--ok-s` | `rgba(102,189,98,.14)` | `rgba(46,138,87,.12)` |
| `--warn-s` | `rgba(217,164,65,.14)` | `rgba(176,116,16,.12)` |
| `--bad-s` | `rgba(224,102,102,.15)` | `rgba(200,62,62,.10)` |
| `--chip` | `#151E24` | `#ECEEF1` |
| `--code-bg` | `#0C1216` | `#FFFFFF` |
| `--code-fg` | `#DCE6EC` | `#000000` |
| `--code-kw` | `#569CD6` | `#0000FF` |
| `--code-ctl` | `#C586C0` | `#AF00DB` |
| `--code-str` | `#CE9178` | `#A31515` |
| `--code-num` | `#B5CEA8` | `#098658` |
| `--code-com` | `#6A9955` | `#008000` |
| `--code-type` | `#4EC9B0` | `#267F99` |
| `--code-fn` | `#DCDCAA` | `#795E26` |
| `--code-var` | `#9CDCFE` | `#001080` |
| `--scrim` | `rgba(2,5,8,.72)` | `rgba(11,11,12,.32)` |
| `--shadow` | `rgba(0,0,0,.75)` | `rgba(16,18,22,.10)` |
| `--specular` | `rgba(255,255,255,.09)` | `rgba(255,255,255,.70)` |
| `--elev-stage` | `inset 0 1px 0 var(--specular), 0 12px 32px -12px rgba(0,0,0,.80)` | `0 1px 2px var(--shadow)` |
| `--elev-panel` | `inset 0 1px 0 var(--specular), 0 12px 28px -10px rgba(0,0,0,.75)` | `0 1px 2px rgba(16,18,22,.04)` |
| `--elev-raised` | `inset 0 1px 0 rgba(255,255,255,.11), 0 16px 36px -12px rgba(0,0,0,.85)` | `0 1rem 2rem -.5rem var(--shadow)` |
| `--elev-modal` | `inset 0 1px 0 rgba(255,255,255,.12), 0 24px 56px -16px rgba(0,0,0,.90)` | `0 2rem 4rem -1rem var(--shadow)` |
| `--elev-tip` | `inset 0 1px 0 var(--specular), 0 8px 20px -6px rgba(0,0,0,.80)` | `0 .5rem 1rem -.5rem var(--shadow)` |
| `--elev-tab` | `inset 0 1px 0 rgba(255,255,255,.08), 0 1px 3px rgba(0,0,0,.55)` | `0 1px 2px rgba(16,18,22,.08)` |
| `--elev-bubble` | `inset 0 1px 0 rgba(255,255,255,.06)` | `none` |
| `--elev-cta` | `inset 0 1px 0 rgba(255,255,255,.35), 0 1px 2px rgba(0,0,0,.60), 0 0 0 1px rgba(82,210,245,.32)` | `inset 0 1px 0 rgba(255,255,255,.45), 0 1px 2px rgba(16,18,22,.12)` |
| `--elev-cta-hi` | `inset 0 1px 0 rgba(255,255,255,.45), 0 2px 10px -2px rgba(82,210,245,.28), 0 0 0 1px rgba(155,233,255,.55)` | `inset 0 1px 0 rgba(255,255,255,.55), 0 2px 6px rgba(30,126,160,.22)` |
| `--elev-drawer-l` | `1rem 0 2rem -1rem var(--shadow)` | `1rem 0 2rem -1rem var(--shadow)` |
| `--elev-drawer-r` | `-1rem 0 2rem -1rem var(--shadow)` | `-1rem 0 2rem -1rem var(--shadow)` |
| `--ambient-hero` | `radial-gradient(64% 38% at 50% 0%, rgba(10,43,57,.42) 0%, transparent 100%)` | `none` |
| `--eo` | `cubic-bezier(.22,1,.36,1)` | · |
| `--fs-xs` | `.75rem` | · |
| `--fs-sm` | `.875rem` | · |
| `--fs-md` | `1rem` | · |
| `--fs-title` | `1.25rem` | · |
| `--read` | `var(--fs-sm)` | · |
| `--fw-r` | `400` | · |
| `--fw-m` | `500` | · |
| `--fw-b` | `600` | · |
| `--ls-title` | `-.03em` | · |
| `--ls-head` | `-.02em` | · |
| `--lh-ctl` | `1` | · |
| `--lh-row` | `1.3` | · |
| `--lh-body` | `1.5` | · |
| `--lh-read` | `1.7` | · |
| `--d-press` | `.1s` | · |
| `--d-close` | `.1s` | · |
| `--d-hover` | `.15s` | · |
| `--d-menu` | `.15s` | · |
| `--d-open` | `.25s` | · |
| `--d-enter` | `.3s` | · |
| `--d-spring` | `.5s` | · |
| `--d-flash` | `1.4s` | · |
| `--d-shine` | `2.2s` | · |
| `--d-blink` | `1s` | · |
| `--d-spin` | `.8s` | · |
| `--d-pulse` | `2s` | · |
| `--d-stagger` | `40ms` | · |
| `--d-tip` | `.5s` | · |
| `--spring` | `linear(0, .076 5%, .244 10%, .438 15%, .619 20%, .769 25%, .88 30%, 1.004 40%, 1.037 50%, 1.032 60%, 1.018 70%, 1.006 80%, 1)` | · |
| `--rel` | `var(--d-spring) var(--spring)` | · |
| `--ic` | `1rem` | · |
| `--ic-stroke` | `1.75` | · |
| `--h-s` | `1.75rem` | · |
| `--h-m` | `2rem` | · |
| `--h-row` | `2.75rem` | · |
| `--t` | `var(--ink)` | · |
| `--sq` | `.75` | · |
| `--r-xs` | `calc(4px * var(--sq))` | · |
| `--r-sm` | `calc(6px * var(--sq))` | · |
| `--r-md` | `calc(8px * var(--sq))` | · |
| `--r-lg` | `calc(12px * var(--sq))` | · |
| `--r-xl` | `calc(16px * var(--sq))` | · |
| `--r-2xl` | `1.5rem` | · |
| `--r-pill` | `999px` | · |
| `--s-1` | `.25rem` | · |
| `--s-1h` | `.375rem` | · |
| `--s-2` | `.5rem` | · |
| `--pad-row` | `.625rem` | · |
| `--s-3` | `.75rem` | · |
| `--s-4` | `1rem` | · |
| `--s-5` | `1.25rem` | · |
| `--s-6` | `1.5rem` | · |
| `--s-8` | `2rem` | · |
| `--s-12` | `3rem` | · |
| `--pad` | `clamp(1rem,3vw,2.5rem)` | · |
| `--col` | `min(100%,48rem)` | · |
| `--sans` | `'IBM Plex Sans',system-ui,sans-serif` | · |
| `--mono` | `'IBM Plex Mono',ui-monospace,monospace` | · |
<!-- tokens:end -->

## Typography

**Interface and messages:** IBM Plex Sans (variable, with system-ui fallback), self-hosted.
**Data:** IBM Plex Mono (with the platform monospace), self-hosted.

**Character:** A plain, slightly technical sans for everything people read and click, and a mono used only where the thing is literally code or data. The pairing is a family, so the two never fight.

### Hierarchy
- **Title** (600, 20px / `--fs-title`, 1.3): the chat header title, the Settings page title, answer h1 and h2. The empty-state heading is the same size at 500.
- **Headline** (600, 16px / `--fs-md`, 1.3): dialog titles, the brand (500), Settings section legends, answer h3 and below.
- **Body** (400, 14px / `--fs-sm`, 1.5): controls, buttons (500), rows, nav, menu items, inputs, the composer.
- **Read** (400, 14px / `--read`, 1.7): answers at a 72ch measure and the user bubble at most 80% of the column; code blocks and tables keep the full column.
- **Label** (500, 12px / `--fs-xs`, 1.3): meta, group and section labels, card heads, tab labels, counts, key hints (plain text, never keycaps).
- **Data** (400, 12px mono): paths, model ids, tool-call signatures, counts, Settings tables, code blocks. Diff counts (+N -M) are 14px sans at 400, 2px apart, in `--add` and `--del`. Tables inside answers are 14px sans.

### Named Rules
**The Four Sizes Rule.** 12, 14, 16 and 20 are the whole scale, named `--fs-xs`, `--fs-sm`, `--fs-md`, `--fs-title`. There is no 11, 13, 15, 18 or 22. A size is chosen by role, never by what fits.

**The Mono Is For Data Rule.** Mono is for code, paths, counts, IDs and key hints. A table header or a field label is a label, so it is sans. Weights are 400, 500 and 600 only.

Headings use `text-wrap: balance` and answers `pretty`. Single-line labels trim to cap height so a button's text sits optically centred.

## Layout

A three-part shell: sidebar, chat, activity rail. The sidebar and rail sit directly on the page with no separators; the chat is a floating stage card between them with an 8px margin above and below. Both side panels collapse (the sidebar from its own button; the rail from the header's Activity button at any width; each choice is remembered on a wide window) and resize (sidebar at least 14rem, rail at least 16rem, each at most 20vw; a file open in the rail's column makes it the file pane, which goes up to 60vw and gives way to the chat down to 28rem and is at least 20rem (its file tree, when open, takes a third of it, 9 to 15rem) and has its own remembered width), dragging is instant, and the handle is a keyboard-operable separator drawn as a short rounded grip (4 by 48px, centred on the edge, floating 4px outside the card on the gutter side, never a full-height line on the card's border). The thread and the composer share one 48rem column (`--col`); reading text stays at a 72ch measure; a question just sent scrolls to the top of the view and stays there while its answer grows below it (Jump to latest follows the end instead); Settings content is at most 44rem, centred on the window, beside a 12.5rem nav column; its Tabs are at most 24rem and a row's control takes at most half the row (a URL field 20rem).

Spacing is a token scale on a 4px base: 4, 8, 12, 16, 20, 24, 32, 48, plus two named in-betweens, 6 (an icon and its label) and 10 (row padding). The page gutter is a clamp (`--pad`, 1rem to 2.5rem). Rows are 32px and controls 28 (S) or 32 (M); under `pointer: coarse` every hit area grows to 44 while the look stays.

The collapsed sidebar is a 4rem icon column. At 68em and below the rail is a right drawer (at most 22rem or 90vw) and the sidebar starts collapsed. At 40em and below (phone) the sidebar is a left drawer (at most 18rem or 85vw), the stage card loses its margin, border, radius and shadow, the Settings nav becomes a select, and the composer bar keeps two rows: the model picker shares the second with Run, its label truncating. A tooltip, menu or dialog opens in the top layer above its trigger so overflow never clips it. A scroller that holds text is a labelled, focusable region.

### Named Rules
**The Tokenised Space Rule.** Every padding, margin, gap and inset is a spacing token. Only 1 to 3px optical nudges and a few centring offsets stay raw, and the CSS lint enforces it.

## Elevation & Depth

Flat by default. Depth comes from the surface ladder (stage card above the page, raised menus above the stage, sunken wells below it) and from 1px hairlines, not from shadows. Shadows are neutral black or ink at low strength and appear only on things that float: the stage card (`0 1px 2px`), menus (`0 1rem 2rem -.5rem`), dialogs (`0 2rem 4rem -1rem`), the floating jump button and the side drawers. Tooltips and the @ and / popup float with a menu-weight shadow. A dialog also dims the page with a scrim and blurs it 4px; the drop zone blurs what is under it.

One decorative exception is owner-approved and kept: the pointer halo (`.glow`), a faint accent radial that follows the pointer; it is off under reduced motion.

### Named Rules
**The No Glow Rule.** Nothing else glows. No coloured shadows, no hover lifts, no gradients on surfaces (the only gradients are the scroll-edge fade masks on the chat list, the rail, popups and code blocks, which fade content out and colour nothing). A surface is told apart by its step and its hairline.

## Shapes

Plain round corners, no squircles: the base radii (4, 6, 8, 12, 16) are multiplied by one scale, `--sq` = .75, which gives 3 (marks, legend swatches), 4.5 (kbd, inline code, tooltips, S controls), 6 (M controls and rows, code boxes), 9 (menus, cards, dialogs, the tabs bar) and 12 (the composer, the drop zone). Pills, switches and meters are 999; circles are 50%. Nested corners are concentric: inner = `max(--r-xs, outer - inset)`. Borders are 1px; there is no grain and no border on a Text button.

## Components

Every control is a shared, prop-driven component; a new screen reuses them rather than restyling. Chrome is text and icons whose colour changes; the accent fill belongs to one action per view.

### Buttons
- **Shape:** 6px corners at M (32px), 4.5px at S (28px); label 14/500, an optional 16px icon leading in `--t-3`.
- **Primary** (`Button variant="primary"`): Arctic fill, ink text, hover brightens 10%. Exactly one per view: the composer's ↵ Send, Save (only when dirty), Create, Confirm, and a question or approval card's Reply or Deny and steer, only once its field has text. One exception: while a run nears its cap, the composer's Answer now also turns Primary. Disabled it goes neutral (`--fill-3` with `--t-3`) rather than dimming the accent.
- **Text** (the default): no fill or border at rest, `--t-2`; hover the Arctic wash plus `--t-hi`; pressed the stronger wash. Cancel, Back to chat, Deny, Retry, Add, Edit and almost everything else. A bare `<button>` looks the same.
- **Stop** (`variant="danger"`): the one tinted button, `--bad-t` on `--bad-s`, hover 28% red. A destructive menu item is red text with no fill.
- **Arm** (`arm="Restore files?"`): Text; the first click swaps the label for the question in red for 3 seconds and the second confirms; an arm button with no label rests as an icon button (28, red on hover) and expands to its question when armed. Deletes never use a dialog.
- **Press and busy:** every button scales to .95 on press and springs back; reduced motion has no scale. Busy cross-fades the label ("Saving…") and disables; spinners are neutral. Disabled is the one opacity-.45 rule.
- **Focus:** one rule, a 2px ring in `--ring` offset 2px (offset -2 inside clipping scrollers), on buttons, rows, fields and links alike.

### Icon buttons
- **Style:** 28px, 4.5px corners, a 16px Tabler outline icon (1.75 stroke; the disclosure chevron is 14px) in `--t-3`, always with an accessible name and a tooltip. At rest there is no fill; hover changes the colour to `--t-hi` and nothing else (see Do's and Don'ts). `aria-pressed` reads as `--t-hi`, not the accent.
- **Variants:** danger (a × that turns `--bad-t` on hover), Status icon (play in `--ok`, stop in `--bad`, a neutral spinner while busy), Floating (32px round, raised, hairline and shadow, for Jump to latest and the lightbox close).

### Rows and selection
- **Row item** (`.ri`, the base of every list row): 32px (44 on touch), 6px corners, 10px side padding, a 16px `--t-3` icon 6px from a 14/400 `--t-2` label. Hover is the Arctic wash plus `--t-hi`. Chats (28px), project groups (muted label, brighter on hover), menu items, Settings nav, search results, thread headers and file rows are all this row.
- **Selected:** one pattern everywhere. An `aria-current` or `aria-selected` row, an open picker, or an open diff row gets the `--accent-s` tint, a 2px left bar in `--accent-t` inset 6px from the top and bottom, and a `--t-hi` label. The bar is a pseudo-element, so the row's own background is the tint. Disclosure heads are not selections.
- **Activity group:** a turn's thoughts, calls and file changes sit under one line (a bolt, a summary, the diff counts, a chevron), with no box and no rules: space and a 12px inset group them. Open, it reads as an account: what the agent said is body text at the column's edge, and the work between two sentences is one `--t-2` line ("Wrote 4 files, edited 4 files", the diff counts, a chevron) that opens to its rows. Only the current group is open while the run works, and it closes when the agent speaks again; one the user opened or closed stays that way. A single step shows as its own row. An allowed call wears a `--t-3` shield before its chevron, with the decision in its tip and body; a denied one keeps its own struck-through row. While the run works the line says what it is doing in shiny text ("Running a command", "Thinking", "Working") and for how long. It is open from the first step of a run, each new row fades in at the end, and the line stays open when the run ends; a turn read from history starts closed. A row's own body has no second box.
- **Chat row:** 28px (S; 44 on touch), one line, the title in 14 `--t-2` and right-aligned state words in 12 `--t-3`, joined by · (pinned, answering, N queued, draft; nothing otherwise). A green LED or an unread dot ends the row, where the ⋯ sits; hover swaps it for the ⋯. A project with a running chat shows the same LED on its header, in the same column (on touch, where the buttons always show, the dot sits before them).

### Question and approval card
One card (`Decision.tsx`) for both, in the thread. A 12/500 `--t-3` label (an approval adds an amber shield and its folder), then the question at 16/500 or the command in a `--sunken` well that wraps, so no part of it is out of sight. Options are `.ri` rows of equal weight with a number and a 12px hint, never filled buttons. The focused row is the selection: arrows, 1 to 9 and Enter act only while the focus is in the card. An approval shows Allow once and the narrowest Always allow; wider scopes wait behind More ways to allow. The last line is always a field: another answer to a question, or Deny with an optional instruction. Esc in the field goes back to the rows; on an approval's rows it denies. On touch the rows get `--fill`, the hint goes under the label and the key hints go. Decided, the card becomes one line.

### Cards and panels
- **Panel** (`.panel`): `--surface`, 1px `--line`, 9px corners; the one bordered surface for rail cards, the approval card, the Verified and Not verified card, answer quotes and tables, Settings sections and the Memory card. A rail card's head is 32px in 12/500 `--t-3`; card hover raises the border to `--edge-hi`. Everything in a rail card starts at one 12px inset: the head, file and fact rows, body text, the field and its button (the same M 32 height).
- **Settings section:** a panel under a 16/600 legend, rows at least 60px tall, each a 14/500 title with a 14 `--t-3` description and the control on the right, a `--line2` hairline between rows.
- **Code surface:** `--code-bg` and `--code-fg`, 1px `--line`, 6px corners, with an optional 32px mono head holding Copy; tool input and output and the terminal use a `--sunken` well instead; the model terminal in the rail is square (no inner radius).

### Inputs and fields
- **Style:** 32px, 6px corners, `--bg` fill, 1px `--line-ui` border, 14px text. The textarea keeps its own height.
- **Search field** (`.sfind`): the one search treatment, the sidebar search and the Settings search alike: a 16px icon inside at the left, a `--sunken` fill, `--line2` border. The sidebar one ends in muted mono hints, `/` and `Ctrl K`, which a click passes through to the field.
- **Composer:** a `--raised` box with a 1px `--edge` hairline and 12px corners: the line stays close to the fill, because a dark one reads as thick and blurry on the corners. Hover and focus turn it `--edge-hi`; the caret shows the focus, and `prefers-contrast: more` adds a 3px inside ring. Above the box sit queued messages (Edit) and the Jump to latest button; typing @ or / opens a popup above it. The bar holds, left to right: Attach, the project chip (a picker: No project, the projects, Add project, Open in Explorer), the Think switch, a no-model note, Answer now (only while a run is live) and the model picker. The main button is icon-only (↵, a 32px square; Stop while a run is live) and its tip and name say what Enter does; with no model ready it is `aria-disabled` and greyed, so the tip "Start a model to send the prompt" still shows.
- **File pane:** the rail's column when a file is open: a tab strip (Activity, whose own tabs are Run, Files and Machine, then one closeable tab per file; the x is a glyph inside its tab, Delete or a middle click closes), a head with the path, a file-tree button, a Diff switch (the same Switch as Think), Copy, Open and a ⋯ menu (Copy path, Download, Search, Show in File Explorer), then the file as numbered lines. Lines are plain nested rows: a hit is a left bar and a bright number, never a tint, because any wash under the syntax colors drops the comment color below 4.5:1; the Diff keeps the add and remove washes by drawing plain text. Stretches the patch leaves out fold into one muted row ("N unchanged lines"). A find bar (Search in the ⋯ menu) has a field, an "n of m" count and Close; with Diff on, a note reads "Changes since this chat started". The tree is disclosure buttons in nested lists (no role=tree) with one tab stop and arrow-key movement, the open file `aria-current`; it has no rule of its own, a gap and the card's edge divide it from the file, and rows are washes with air on both sides. Under 20rem of pane the head drops its path (the tab names the file). On touch the + is a 44px box and the rail's resize handle is a 24px strip reaching into the chat, never over the file's lines. A "+" shows on one hot line (pointer or arrow keys) and opens a one-line comment box under it; there is never a button on every line.
- **Empty state and browser frame:** an empty rail card is a quiet line or a 40px dashed ring with a title and hint; the agent browser's screenshot sits in an inset panel with a mono URL bar.
- **Switch:** 36 by 20, flat. Off is a `--fill-3` track with an inset `--line-ui` ring, on is the Arctic fill; a 16px flat knob with a hairline moves on the spring and stretches to 19px while pressed.

### Navigation
- **Tabs:** a `--sunken` track with a single `--fill-2` pill that slides to the selected tab on the spring; 12/500 labels, `--t-3` and `--t-hi` selected; Left and Right move and select. The Settings page nav uses the same sliding pill in `--accent-s`, carrying the selected 2px `--accent-t` bar with it.
- **Menus** (`Menu`): a raised, 9px-cornered popover with a 1px `--line`, 4px padding, rows are `.ri`, a 12/500 group label, a 1px separator bleeding to the edge, key hints in 12 mono. It opens below its anchor and flips when there is no room; opacity plus a .97 scale.
- **Brand mark** (`Logo`, sidebar, 24px): in the app, an ink R (`--t-hi`) with accent swooshes, dot and leg, no tile; the tiled teal icon is only for the OS.
- **Dialog:** one shell with a 44px head (16/600 title, × at the right, hairline below), a body that alone scrolls, and a foot with Text then Primary. Standard is 800 wide, small is 520 (80dvh at most), the file preview 1100 by 88dvh. A page with a reference table too long for its rows (Agent limits) keeps it in a dialog opened by one text button at the bottom, and marks the rows it covers with a plain " *".

### Pills and meters
- **Pill** (`.pill`): a 12/500 capsule on `--fill`, with tone variants for ok, warn and bad; used for counts and run outcomes.
- **Context meter:** neutral steps plus sand and rose as series, never the accent; its percentage turns `--warn-t` at 70% and `--bad-t` at 90%. Above it the Stop signals card shows the failure score meter, tool calls and the repeat guard.

### Motion
One easing (`--eo`, cubic-bezier(.22,1,.36,1)) and one spring (stiffness 300, damping 25, about .5s) carry everything: the switch knob, the sliding pill, every collapse and the press release. Durations are tokens from 100ms (press, every close) to 300ms (entering content). Rail cards rise in once with a 40ms stagger. View transitions handle the Settings page change, a reordered chat list, the theme switch and the sidebar and rail collapse; a chat switch is instant. Live state is the only thing that loops: shiny text on a thinking label or a running tool row, step spinners, the caret and the wait-dot blink. Diff counts count up. Under reduced motion there are no animations, view transitions or transforms: transitions shrink to 100ms opacity and colour fades, and the live loops become a slow opacity pulse so busy stays visible.

## Do's and Don'ts

### Do:
- **Do** let ink and paper carry the screen and keep the Arctic accent to its short list (Primary fill, focus ring, links, the selected row, the switch's on track, hover and press washes).
- **Do** use only the sizes 12, 14, 16 and 20, and only the three weights 400, 500 and 600.
- **Do** make every colour, size, space, radius and duration a token, and build new surfaces from the existing shared components with their props.
- **Do** keep icon buttons without a fill at all times, hover included: hover changes the colour only (`--t-3` to `--t-hi`).
- **Do** mark selection one way everywhere: the `--accent-s` tint plus a 2px left bar in `--accent-t`, in the chat list, search results, pickers and the Settings nav alike.
- **Do** give a project row in the sidebar the same hover wash as every other row.
- **Do** keep one Primary button per view (Answer now near the run cap is the one second) and make every other action a Text button.
- **Do** pair every warning or error colour with an icon or words, and use the `-t` text variant for status text.
- **Do** give every icon-only control an accessible name and a tooltip, and keep the 2px focus ring on everything focusable.
- **Do** show live state with the steady green LED or shiny text, and keep a busy signal under reduced motion.
- **Do** keep the harness from exporting files: no CSV or report downloads. Producing files is the agent's job, so the UI never offers a Save or Export of its own output.

### Don't:
- **Don't** fill a button other than Primary and Stop, and don't give a Text button a border.
- **Don't** use the accent for borders, chrome text, spinners, checks, tags, status or data series.
- **Don't** use sand or rose for status, or green for the accent.
- **Don't** add a size between the four (no 11, 13, 15, 18, 22), a raw hex, or a raw pixel for padding, radius or duration.
- **Don't** add shadows for decoration, hover lifts, glows (the pointer halo is the single kept exception), gradients on surfaces (the scroll-edge fade masks are not one), gradient text (shiny text on a live state is the one sweep) or squircle corners.
- **Don't** loop, pulse or sweep anything that isn't live, and don't animate streamed text or blur or scale in a label or icon swap.
- **Don't** show "0/x", "n/0" or "null"; what doesn't apply isn't rendered.
- **Don't** colour inline code, and don't set UI labels in mono.
- **Don't** introduce a second selection treatment, a second button fill, or a variant of a shared component for one screen.
