# Najizni interface design

A native desktop app built with Flet. Goal: simple enough for anyone, polished enough to feel like a real product. Nothing here is implemented yet.

## Decisions

- **Layout:** left sidebar (right sidebar in Arabic).
- **Separate sections:** Transcribe, Summarize, Chat and Exam are separate tools, each with its own screen and its own file picker. They do not share one combined screen.
- **Parallel work:** a long job keeps running when you switch sections. You can transcribe one file while you summarize or chat with another.
- **Workflow setting:** in Settings, *Separate tools* (default) or *Automatic*: add a file once and the steps you tick (transcribe, summarize, prepare chat, make exam) run one after another on the same file.
- **Jobs at the same time:** a setting (1–3, default 2 for 16 GB of RAM). Extra jobs wait in a queue.
- **Library:** included in v1, so long files are processed once and reopened later.
- **Interface language:** Arabic and English from the start. Arabic uses a full right-to-left layout.

## Look: "calm study desk"

| Token | Light | Dark |
|---|---|---|
| Background | `#F6F7F9` | `#0F1115` |
| Sidebar | `#FFFFFF` | `#14171D` |
| Cards | `#FFFFFF` | `#1A1E26` |
| Text | `#14171D` | `#E7E9EE` |
| Secondary text | `#596273` | `#A0A8B6` |
| Borders | `#E1E4EA` | `#2A2F3A` |
| Accent (default teal) | `#0F766E` | `#5EEAD4` |
| Accent background | `#E3F2EF` | `#123A37` |

- One accent color only, used for the main button, the active section and progress bars. The user can switch it in Settings: teal (default), indigo (`#4338CA` / `#A5B4FC`) or green (`#15803D` / `#86EFAC`).
- Light, Dark or System theme.
- Font: **IBM Plex Sans Arabic**, which covers Arabic and English in one family. Bundled with the app, so it works offline.
- Rounded corners: 10 px for buttons and inputs, 16 px for cards.
- Every text color passes WCAG AA contrast (4.5:1) on its background.

## Where icons and actions go

The same rule on every screen, so people always know where to look:

| Place | What goes there |
|---|---|
| Sidebar, top | App name, then the four tools: Transcribe, Summarize, Chat, Exam. Icon before the label. |
| Sidebar, middle | Library (past files). |
| Sidebar, bottom | Language switch and theme button, then Settings. Things you change rarely live at the bottom. |
| Sidebar badges | Number of running jobs per section, so background work is always visible. |
| Screen header, end | The screen's main action (e.g. *Add files*, *Summarize*). One accent-colored button per screen. |
| End of each row | Per-item actions as icon buttons: pause, stop, copy, export. |
| Footer | "Runs on your device" lock badge and the models in use. |

In Arabic, everything mirrors: "start" means right and "end" means left.

**Icons:** simple outline icons (1.8 px stroke, rounded ends), always next to a text label except small row actions, which have a tooltip and an accessible label. Suggested set, from the free [Lucide](https://lucide.dev) icon family: `mic` (Transcribe), `align-left` (Summarize), `message-square` (Chat), `clipboard-check` (Exam), `folder` (Library), `sliders-horizontal` (Settings), `upload`, `pause`, `x`, `copy`, `download`, `lock`, `globe`, `moon`.

All buttons are at least 44 × 44 px, so they are easy to hit.

## Screens

### Transcribe
Header with *Add files*. A drop area for audio, video or documents, with Language (auto, Arabic, English) and Type (lecture, meeting). Below it, the **Jobs** list: each job shows its file, a progress bar, its status ("part 11 of 23"), time left, and pause/stop buttons.

### Summarize
Pick a file from the library (or add one), then *Summarize*. Shows **Summary**, **Key points**, **Definitions** (lecture) or **Decisions** and **Action items** (meeting), and **Section summaries** for long recordings, each with its timestamp. Copy and export buttons on each card. A strip at the top shows jobs running in other sections.

### Chat
Pick a file, then chat. Each answer ends with source chips such as `[12:40]` or `p. 3`; clicking one opens that spot in the transcript. Suggested questions appear on an empty chat.

### Exam
Pick a file, choose the number and type of questions, then *Generate*. Answer, then *Check answers* for a score, the correct answers and explanations. Export to Markdown.

### Library
All processed files, with search. Opening one shows its transcript, summary, chat and exam.

### Settings
Workflow (separate or automatic, steps to run, jobs at the same time), Appearance (theme, accent color, interface language), Models and storage (models in use, data folder, *Run setup check*).

### First-run setup
Shown once: checks Python, audio decoding and Ollama, detects RAM/GPU, suggests model sizes, then downloads models with a progress bar and shows where they are stored. Each missing piece has a help link for the user's OS.
