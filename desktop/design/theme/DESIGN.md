---
name: Obsidian Tech
colors:
  surface: '#131313'
  surface-dim: '#131313'
  surface-bright: '#3a3939'
  surface-container-lowest: '#0e0e0e'
  surface-container-low: '#1c1b1b'
  surface-container: '#201f1f'
  surface-container-high: '#2a2a2a'
  surface-container-highest: '#353534'
  on-surface: '#e5e2e1'
  on-surface-variant: '#c4c7c8'
  inverse-surface: '#e5e2e1'
  inverse-on-surface: '#313030'
  outline: '#8e9192'
  outline-variant: '#444748'
  surface-tint: '#c6c6c7'
  primary: '#ffffff'
  on-primary: '#2f3131'
  primary-container: '#e2e2e2'
  on-primary-container: '#636565'
  inverse-primary: '#5d5f5f'
  secondary: '#4edea3'
  on-secondary: '#003824'
  secondary-container: '#00a572'
  on-secondary-container: '#00311f'
  tertiary: '#ffffff'
  on-tertiary: '#213145'
  tertiary-container: '#d3e4fe'
  on-tertiary-container: '#56657c'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#e2e2e2'
  primary-fixed-dim: '#c6c6c7'
  on-primary-fixed: '#1a1c1c'
  on-primary-fixed-variant: '#454747'
  secondary-fixed: '#6ffbbe'
  secondary-fixed-dim: '#4edea3'
  on-secondary-fixed: '#002113'
  on-secondary-fixed-variant: '#005236'
  tertiary-fixed: '#d3e4fe'
  tertiary-fixed-dim: '#b7c8e1'
  on-tertiary-fixed: '#0b1c30'
  on-tertiary-fixed-variant: '#38485d'
  background: '#131313'
  on-background: '#e5e2e1'
  surface-variant: '#353534'
typography:
  display:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: '600'
    lineHeight: 40px
    letterSpacing: -0.02em
  headline:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
    letterSpacing: -0.01em
  title:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '500'
    lineHeight: 24px
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  code-block:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 22px
  data-label:
    fontFamily: JetBrains Mono
    fontSize: 11px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.05em
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  unit: 4px
  xs: 4px
  sm: 8px
  md: 16px
  lg: 24px
  xl: 40px
  sidebar-width: 260px
  max-width-content: 900px
---

## Brand & Style

This design system is engineered for a high-performance local AI environment, emphasizing precision, technical depth, and a premium developer aesthetic. The style merges **Minimalism** with **Glassmorphism**, specifically optimized for macOS-style dark modes.

The interface evokes a "command center" feel—highly functional yet aesthetically refined. It utilizes deep, ink-like blacks to create a focused environment, punctuated by razor-sharp typography and vibrant functional accents. The goal is to feel like a high-end physical hardware interface translated into software: weighted, responsive, and impeccably organized.

## Colors

The palette is built on a foundation of absolute blacks and deep grays to maximize contrast and reduce eye strain during long technical sessions.

- **Primary (White):** Used for primary actions and high-priority text. It represents clarity and intent.
- **Secondary (Vibrant Green):** Reserved exclusively for status indicators, active AI processing states, and successful system hooks.
- **Tertiary (Slate Gray):** Utilized for secondary text, metadata, and structural borders.
- **Neutral (Obsidian):** The base background layer, providing the canvas for translucent overlays.

**Surface Tiers:**
- Base: `#0A0A0A` (Deepest)
- Surface: `#171717` (Cards and Sidebars)
- Overlay: `rgba(23, 23, 23, 0.8)` with `backdrop-filter: blur(20px)`

## Typography

The typography strategy differentiates between "Interface" and "Information." 

**Inter** handles all UI navigation, buttons, and conversational text, providing a human-centric feel to the AI assistant. 
**JetBrains Mono** is utilized for technical data-points, terminal outputs, and system status labels. This creates a clear visual distinction between the assistant's personality and the underlying technical architecture.

For mobile-specific views, `display` scales down to `24px` with a tighter `28px` line-height to maintain density without sacrificing legibility.

## Layout & Spacing

This design system uses a **Fluid Grid** with fixed-width sidebars, mimicking the standard macOS application structure. 

- **Density:** High. Margins are generous (24px) to provide focus, but internal gutters are tight (8px-12px) to allow for data-dense tables and logs.
- **Sidebars:** Utilize `260px` fixed width with a semi-transparent background to allow system wallpaper colors to bleed through subtly.
- **Content Area:** Main AI interaction window is centered with a max-width of `900px` to maintain optimal line lengths for reading technical documentation.
- **Breakpoints:** 
  - Mobile (<768px): Sidebar collapses into a bottom-sheet; margins reduce to 16px.
  - Tablet (768px-1024px): Two-column layout.
  - Desktop (>1024px): Three-column layout (System Monitor / Chat / Details).

## Elevation & Depth

Depth is conveyed through **Tonal Layers** and **Vibrancy**, rather than heavy shadows.

1.  **Level 0 (Base):** Absolute black `#000000` or `#0A0A0A`.
2.  **Level 1 (Sidebars/Panels):** Tonal shift to `#171717` with a 1px solid border of `#262626`.
3.  **Level 2 (Active Modals/Popovers):** `rgba(30, 30, 30, 0.7)` with a `40px` backdrop blur. This creates the signature macOS "vibrancy" effect.
4.  **Borders:** Instead of shadows, use 1px inner strokes. For active elements, use a `white` stroke at `10%` opacity to simulate a light-catching edge.

## Shapes

The shape language is "Apple-standard." Elements utilize a `0.5rem` (8px) base radius, which feels modern and integrated with the macOS environment. 

- **Large Containers:** Use `rounded-xl` (24px) for the main application window or detached floating panels.
- **Buttons & Inputs:** Use the base `8px` radius. 
- **Status Pills:** Use a fully rounded pill shape to distinguish them from interactive buttons.

## Components

### Buttons
- **Primary:** Solid white background with black text. No shadow, 1px subtle glow on hover.
- **Ghost:** Transparent background with `#262626` border. Text in white.
- **Action Icons:** 32x32px hit area, no border, white icon at 70% opacity, moving to 100% on hover.

### AI Chat Bubbles
- **User:** Right-aligned, dark gray (`#262626`) background, white text.
- **Assistant:** Left-aligned, no background, simple white text. A subtle 2px vertical green line marks the "processing" state on the left border.

### Input Fields
- **Command Bar:** Large, centered, with `backdrop-filter: blur`. Uses `JetBrains Mono` for the prompt prefix (`> `).
- **Focus State:** 1px white border with a very soft `2px` outer glow.

### Data Tables (Power User View)
- Borderless rows with 1px slate-gray separators at 10% opacity.
- Header text uses `data-label` style (Monospace, uppercase).
- Numerical data is always monospaced and right-aligned for vertical scanning.

### Status Indicators
- A small 8px circle. Solid green for "Ready," pulsing green for "Thinking," and slate-gray for "Idle."