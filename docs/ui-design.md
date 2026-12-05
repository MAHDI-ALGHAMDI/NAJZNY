# Najizni interface design

A native desktop app built with Flet. Goal: simple enough for anyone, polished enough to feel like a real product. Implemented in `src/najizni/ui/` (v1); run `najizni-app --demo` to see it with sample data.

## Decisions

- **Layout follows the interface language:** English reads left to right, with the sidebar on the left. Arabic reads right to left, with the sidebar on the right. Switching the language mirrors the whole app at once. In Flet this is `page.rtl = True` for Arabic, so there is one layout, not two. Timestamps, numbers and model names stay left to right inside Arabic text.
- **Separate sections:** Transcribe, Summarize, Chat and Exam are separate tools, each with its own screen and its own file picker. They do not share one combined screen.
- **Parallel work:** a long job keeps running when you switch sections. You can transcribe one file while you summarize or chat with another.
- **Workflow setting:** in Settings, *Separate tools* (default) or *Automatic*: add a file once and the steps you tick (transcribe, summarize, prepare chat, make exam) run one after another on the same file.
- **Jobs at the same time:** a setting (1–3, default 2 for 16 GB of RAM). Extra jobs wait in a queue.
- **Library by subject:** included in v1. You create subjects (History, Physics…); every file belongs to one subject, and new files go to *Unsorted*. Files are processed once and reopened later.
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
| Accent (default green) | `#15803D` | `#86EFAC` |
| Accent background | `#E6F4EA` | `#163923` |

- One accent color only, used for the main button, the active section and progress bars. The user can switch it in Settings › Appearance: green (default), teal (`#0F766E` / `#5EEAD4`), indigo (`#4338CA` / `#A5B4FC`), orange (`#C2410C` / `#FDBA74`) or violet (`#6D28D9` / `#C4B5FD`).
- Light, Dark or System theme.
- Font: **IBM Plex Sans Arabic**, which covers Arabic and English in one family. Bundled with the app, so it works offline.
- Rounded corners: 10 px for buttons and inputs, 16 px for cards.
- Every text color passes WCAG AA contrast (4.5:1) on its background.

## Logo

The name نجزني means "get it done for me", so the mark is about speed and finishing.

- **At rest: logo A, "speed ن".** The letter ن with two short speed lines, as if it is moving forward. Used for the app icon, the sidebar and the first-run screen.
- **While a job runs: logo D, "progress ring".** The ن sits inside a ring that fills with the real progress of the running jobs (their average). When everything is done the ring closes and the mark goes back to A.
- **Animation:** the ring grows with progress (stroke-dashoffset), and after it completes it fades out while the speed lines slide back in (about 0.4 s). People who turn on "reduce motion" get the change without the movement.
- **v1:** the sidebar mark switches to a Flet `ProgressRing` around the ن while jobs run. **v2:** the polished morph between A and D.

SVG (64 × 64 view box, accent color, 4.5 px rounded stroke):

```svg
<!-- A: speed ن -->
<path d="M14 30c0 14 10 20 18 20s18-6 18-20"/><circle cx="28" cy="17" r="5"/><path d="M39 13h13M41 21h8"/>
<!-- D: progress ring (stroke-dasharray 163.4 = full ring) -->
<circle cx="32" cy="32" r="26" stroke-dasharray="163.4" transform="rotate(-90 32 32)"/>
<path d="M21 31c0 10 6 14 11 14s11-4 11-14"/><circle cx="32" cy="22" r="3.5"/>
```

## Where icons and actions go

The same rule on every screen, so people always know where to look:

| Place | What goes there |
|---|---|
| Sidebar, top | App name, then the four tools: Transcribe, Summarize, Chat, Exam. Icon before the label. |
| Sidebar, middle | Library, with your subjects listed under it. |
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
Three levels, so a busy term stays tidy:

1. **Subjects:** your subjects (History, Physics…) with the number of files in each, plus *Unsorted*. *New subject*, rename and delete (only when empty) are here. A search box looks through every subject.
2. **A subject:** its files, newest first, each with small badges showing what is ready (transcript, summary, exam).
3. **A file:** the video, audio or document itself, then its transcript, summary and exam, with the actions *Summarize*, *Make exam*, *Chat* and *Move to subject*. Steps not done yet show a button instead of a badge.

When you add a file in any section you can pick its subject; otherwise it goes to *Unsorted* and you can move it later. Removing a file from the library never deletes the original recording.

### Settings
From top to bottom:

- **Language model:** *Ollama* or *Another local app*. For a local app, a *Which app* list (LM Studio, llama.cpp server, Jan, Other) fills the *Address* field. **Connect** lists the program's models in the background and fills the *Chat model* and *Embedding model* lists, with *Automatic* first. A status line says connected, not running (with what to do), or that an online address is not allowed. Changing the program resets the model names to *Automatic*.
- **Transcription (Whisper):** *Automatic / Fast / Balanced / Best*, with one line under it naming the size, its download and its speed and accuracy. *Advanced* opens a list of every size. A note says new sizes download on first use and finished transcripts are kept.
- **Workflow:** separate or automatic, steps to run, jobs at the same time.
- **Appearance:** theme, accent color, interface language.
- **Data folder:** where files are kept, and *Run setup check*.

A change applies to the next job; jobs already running keep their models. The footer shows the Whisper size and chat model in use. In the Library, a transcript shows *Transcribed with medium* and offers *Transcribe again*.

In Arabic, sizes use Arabic units (*1.6 غيغابايت*), so the number and unit read in order inside right-to-left text.

### First-run setup
Shown on the first start, without the sidebar, until **Continue** is pressed (`prefs.setup_done`). From top to bottom:

- Logo A, "Welcome to Najizni", and the interface-language switch.
- **This computer:** system, RAM and GPU, and the models chosen for it, with a note that they can be changed in Settings › AI models.
- **Checks:** the setup checks (Python, RAM, audio decoding, the model program), run in the background, with *Check again*.
- **Models:** the Whisper size (with its download size), the chat model and the embedding model, each *ready* or *not downloaded*. **Download models** runs one background job: Whisper first, then the Ollama models through Ollama's own API, with real byte progress, pause and resume. If Ollama is not running, a red line says how to fix it. With another local app (LM Studio...), the screen says to load the models there and offers *Connect*. The folder where Whisper models are kept is shown.
- **Continue**, with a note that missing models can be downloaded later.

Settings › Data folder has *Run first-time setup again*; `najizni-app --setup` opens it too. File paths are shown left to right inside Arabic text (a left-to-right mark in front), so their slashes stay in place.
