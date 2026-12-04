# Najizni

**Turn lectures and meetings into transcripts, summaries, a searchable chat, and practice exams. Everything runs on your own computer.**

Najizni is a free, open-source desktop app for students and professionals. Drop in a recording, and it transcribes the speech, writes a summary, lets you ask questions about the content, and builds an exam so you can test yourself. Your recordings never leave your device.

> **Status: early development.** The architecture and interface are being designed. The install steps below describe the target setup and will work once the first release is published. See the [roadmap](#roadmap).

---

## Features

| Feature | What it does |
|---|---|
| **Transcription** | Converts audio and video (mp3, wav, m4a, mp4, mkv) into timestamped text. Arabic and English. |
| **Summaries** | Short summary, key points, and definitions. Lecture and Meeting styles (meeting style adds decisions and action items). |
| **Chat (RAG)** | Ask questions about a recording. Answers cite the moment in the recording they came from. |
| **Exam maker** | Generates multiple-choice and short-answer questions with answers and explanations. Export to Markdown. |
| **100% local** | Speech recognition and the language model run on your machine. No account, no API key, no telemetry. |

## Who is it for?

- **Students** (primary): record a lecture, get notes, then quiz yourself before the exam.
- **Professionals**: transcribe and summarize meetings without uploading sensitive audio to a cloud service.

> If you record other people, make sure you have their consent.

## Supported platforms

macOS, Linux, and Windows.

## Requirements

| | Minimum | Recommended |
|---|---|---|
| RAM | 16 GB | 16 GB or more |
| Disk | 10 GB free (models are large) | 20 GB |
| GPU | Not required | NVIDIA GPU (Linux/Windows) or Apple Silicon makes it faster |
| Python | 3.11+ | 3.12 |

Transcription on CPU is slower than real time for long recordings. A one-hour lecture may take a while without a GPU.

## Installation

You need three things besides Najizni itself: Python, **ffmpeg** (reads audio and video), and **Ollama** (runs the language model locally).

### 1. Install ffmpeg

| OS | Command |
|---|---|
| macOS | `brew install ffmpeg` |
| Ubuntu / Debian | `sudo apt install ffmpeg` |
| Windows | `winget install Gyan.FFmpeg` |

### 2. Install Ollama

Download it from <https://ollama.com/download> (macOS, Linux, Windows), then start it.

### 3. Install Najizni

```bash
git clone https://github.com/MAHDI-ALGHAMDI/najzny.git
cd najzny
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows (PowerShell)
# .venv\Scripts\Activate.ps1
pip install -e .
```

### 4. Check your setup *(planned)*

```bash
python scripts/setup.py
```

This will check Python, ffmpeg and Ollama, detect your RAM and GPU, pick model sizes that fit your machine, and download the models on first run. Model downloads are several GB, so expect a wait the first time.

### 5. Run *(planned)*

```bash
najizni
```

Detailed per-OS guides will live in [`docs/`](docs/).

## How it works

```
 Audio / Video
      │
      ▼
 ffmpeg ──► audio extraction
      │
      ▼
 faster-whisper ──► timestamped transcript (Arabic / English)
      │
      ├──► Summary chain ──► summary, key points
      │
      ├──► Chunk + embed ──► Chroma vector store ──► RAG chat (with citations)
      │
      └──► Exam chain ──► validated questions + answers
                 ▲
                 │
      Local LLM (Ollama), orchestrated with LangChain
```

- **Speech to text:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper), with models from Hugging Face.
- **Language model:** a quantized open model served by [Ollama](https://ollama.com).
- **Orchestration:** [LangChain](https://www.langchain.com/) chains for summaries, retrieval, and exams.
- **Retrieval:** multilingual embeddings plus a local [Chroma](https://www.trychroma.com/) store, so Arabic and English both work.
- **Interface:** a native desktop app built with [Flet](https://flet.dev). See [`docs/ui-design.md`](docs/ui-design.md).

## Repository layout

```
najzny/
├── README.md
├── pyproject.toml
├── src/najizni/        # application code (transcription, summaries, RAG, exams, UI)
├── scripts/            # setup and environment checks
├── docs/               # install guides and UI design
└── tests/              # automated tests
```

## Roadmap

- [ ] **v0.1**: project scaffold, setup check, transcription
- [ ] **v0.2**: summaries (lecture style first)
- [ ] **v0.3**: chat over a recording (RAG)
- [ ] **v0.4**: exam maker
- [ ] **v0.5**: polished desktop UI and installers for macOS, Linux and Windows
- [ ] **v1.0**: first stable release
- [ ] **v2**: AI agent in the chat tab (search the transcript, summarize a section, or quiz on a topic), meeting speaker labels

## Contributing

Issues and pull requests are welcome. Please open an issue first for large changes.

## License

[MIT](LICENSE)
