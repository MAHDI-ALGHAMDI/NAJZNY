# Najizni interface design

A native desktop app built with Flet. Goal: simple enough for anyone, polished enough to feel like a real product. Nothing here is implemented yet.

## Decisions

- **Layout:** left sidebar.
- **Library:** included in v1, so long files are processed once and reopened later.
- **Interface language:** Arabic and English from the start, with a switch in the header. Arabic uses a full right-to-left layout.

## Principles

1. **One task per screen.** No menus to hunt through.
2. **Left sidebar, five steps**, in the order people use them: Upload → Transcript → Summary → Chat → Exam.
3. **Always show progress.** Transcription and model downloads are slow; never a frozen window.
4. **Plain-language errors**, with a button that fixes the problem when possible (e.g. "ffmpeg not found: show me how to install it").
5. **Arabic and English**: full right-to-left layout when the interface or content is Arabic; text direction is chosen per language.
6. **Light and dark themes**, following the system setting.
7. **Local and private**: a small "Runs on your device" badge in the footer.

## Window layout

```
┌───────────────────────────────────────────────────────────────┐
│  Najizni                                        [AR | EN] [☾] │
├──────────────┬────────────────────────────────────────────────┤
│  ▸ Upload    │                                                │
│  ▸ Transcript│                 (active screen)                │
│  ▸ Summary   │                                                │
│  ▸ Chat      │                                                │
│  ▸ Exam      │                                                │
│              │                                                │
│  Library     │                                                │
│  • Physics 3 │                                                │
│  • Team sync │                                                │
├──────────────┴────────────────────────────────────────────────┤
│  🔒 Runs on your device            Model: small · llama (Ollama) │
└───────────────────────────────────────────────────────────────┘
```

The **Library** lists past recordings so a user can reopen their transcript, summary, chat and exam.

## Screens

### 1. Upload
```
┌──────────────────────────────────────────────┐
│   Drop a lecture, meeting or document here   │
│              or [ Choose file ]              │
│   Audio/video: mp3 · wav · m4a · mp4 · mkv   │
│   Documents:   txt · pdf · docx              │
├──────────────────────────────────────────────┤
│  Type:   (•) Lecture   ( ) Meeting           │
│  Language:  [ Auto-detect ▾ ]                │
│                                              │
│                [ Start ]                     │
└──────────────────────────────────────────────┘
   ▓▓▓▓▓▓▓░░░░░░░  Transcribing… 48%  ~6 min left
```

Documents (txt, pdf, docx) skip transcription. Long jobs keep running if the user switches screens, and resume after the app is reopened.

### 2. Transcript
Scrollable text with timestamps. Click a timestamp to jump. Search box, edit-in-place for fixing mistakes, and **Copy / Export (.txt, .srt, .md)**.

### 3. Summary
Cards: **Summary**, **Key points**, **Definitions** (lecture) or **Decisions** and **Action items** (meeting). For long recordings, a **Sections** list shows a summary for each 20–30 minute part. Buttons: Regenerate, Copy, Export.

### 4. Chat
Chat bubbles. Each answer ends with source chips such as `[12:40]`; clicking one opens that point in the Transcript. A few suggested questions appear on an empty chat.

### 5. Exam
```
 Questions: [ 10 ▾ ]   Type: [ Multiple choice ▾ ]   [ Generate ]
 ─────────────────────────────────────────────────
 Q1. What does …?
   ( ) A   ( ) B   ( ) C   ( ) D
 …
 [ Check answers ]   → score, correct answers, explanations
 [ Export to Markdown ]
```

### First-run setup screen
Shown once: checks Python, ffmpeg and Ollama, detects RAM/GPU, suggests model sizes, then downloads models with a progress bar and the disk location. Each missing piece shows a one-click help link for the user's OS.
