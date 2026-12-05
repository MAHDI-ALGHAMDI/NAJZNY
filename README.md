# Najizni

**Turn lectures and meetings into transcripts, summaries, a searchable chat, and practice exams. Everything runs on your own computer.**

Najizni is a free, open-source desktop app for students and professionals. Drop in a recording, and it transcribes the speech, writes a summary, lets you ask questions about the content, and builds an exam so you can test yourself. Your recordings never leave your device.

> **Status: early development.** Installers for Windows and Apple Silicon Macs are being tested, and Najizni has not yet been tested end to end with real models on every system. See the [roadmap](#roadmap).

| Transcribe, with jobs running in the background | Library, sorted by subject |
|---|---|
| ![Transcribe screen](docs/screenshots/transcribe.png) | ![Library screen](docs/screenshots/library.png) |
| **Arabic summary** (right-to-left) | **Chat with sources** (dark theme) |
| ![Arabic summary](docs/screenshots/arabic-summary.png) | ![Arabic chat in dark theme](docs/screenshots/arabic-chat-dark.png) |

---

## Features

| Feature | What it does |
|---|---|
| **Transcription** | Converts audio and video (mp3, wav, m4a, mp4, mkv) into timestamped text. Arabic and English. Built for long recordings (4+ hours). |
| **Documents** | Text, PDF and Word (.docx) files skip transcription and go straight to summary, chat and exam. |
| **Library** | Organize files by subject (History, Physics…). Every file you process is saved, so you can reopen its transcript, summary, chat and exam without processing it again. |
| **Summaries** | Short summary, key points, and definitions. Lecture and Meeting styles (meeting style adds decisions and action items). |
| **Chat (RAG)** | Ask questions about a recording. Answers cite the moment in the recording they came from. |
| **Exam maker** | Generates multiple-choice and short-answer questions with answers and explanations. Export to Markdown. |
| **100% local** | Speech recognition and the language model run on your machine. No account, no API key, no telemetry. |

## Who is it for?

- **Students** (primary): record a lecture, get notes, then quiz yourself before the exam.
- **Professionals**: transcribe and summarize meetings without uploading sensitive audio to a cloud service.

> If you record other people, make sure you have their consent.

## Supported platforms

macOS, Linux, and Windows. Installers: Windows 10/11 (64-bit) and Apple Silicon Macs; Linux installs from source.

## Requirements

| | Minimum | Recommended |
|---|---|---|
| RAM | 16 GB | 16 GB or more |
| Disk | 10 GB free (models are large) | 20 GB |
| GPU | Not required | NVIDIA GPU (Linux/Windows) or Apple Silicon makes it faster |
| Python (source install only) | 3.11+ | 3.12 |

## Long recordings

There is no length limit: a 3–4 hour lecture works. The real costs are time and disk space.

- Files are never loaded whole. Audio is read 10 minutes at a time, straight from the original file (video included), so memory stays low however long the recording is.
- Transcription **saves progress** after every 10-minute part, so if the app closes it resumes instead of starting over.
- Summaries are made per section (about 20–30 minutes each) and then combined, so you get both a full summary and a section summary.
- Chat and exams draw on the whole recording, not just the beginning.

Speed depends on your hardware. An NVIDIA GPU is much faster than a CPU, and on an ordinary laptop a 4-hour lecture can take longer to transcribe than to watch. The app shows progress and time remaining.

## Installation

**Windows and Apple Silicon Macs:** download the installer and follow [docs/install.md](docs/install.md). No Python or terminal is needed; the app helps you get Ollama on its first start.

**Linux, or to work on the code:** install from source as below.

### From source

You need two things besides Najizni itself: **Python 3.11+** and a program that runs the language model locally: **Ollama** (used below), or LM Studio, llama.cpp or Jan (see [Choosing models](#choosing-models)). No separate ffmpeg install is needed: audio and video decoding comes bundled with the Python packages.

> **Testing on Windows or macOS?** Follow [docs/testing-on-your-computer.md](docs/testing-on-your-computer.md): it walks through the install and a trial run that saves a report.

#### 1. Install Ollama

Download it from <https://ollama.com/download> (macOS, Linux, Windows), then start it.

#### 2. Install Najizni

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

#### 3. Check your setup

```bash
python scripts/setup.py          # check only
python scripts/setup.py --pull   # also download the models
```

This checks Python, audio decoding and Ollama, detects your RAM and GPU, and picks model sizes that fit your machine. With `--pull` it downloads the models. They are several GB, so expect a wait the first time. Anything missing is listed with the command that fixes it on your OS.

To choose models yourself, see [Choosing models](#choosing-models). `NAJIZNI_HOME` changes where your data is stored.

#### 4. Try it from the command line

Everything the app does is also available from the command line:

```bash
najizni transcribe lecture.mp4             # add --lang ar or --lang en to skip detection
najizni summarize lecture.mp4              # transcribes first if needed
najizni summarize meeting.m4a --kind meeting
najizni summarize chapter4.pdf             # documents work too
najizni summarize lecture.mp4 --subject History   # put it in a subject (created if new)
```

Chat with a lecture or a document. Answers come only from that file and show where they came from, like `[12:40]` or `[p. 3]`:

```bash
najizni chat lecture.mp4                   # ask in a loop; an empty line ends the chat
najizni chat chapter4.pdf -q "What are the three laws?"
najizni chat lecture.mp4 --new             # forget the earlier conversation
```

The first chat with a file prepares a search index for it (once; it resumes if stopped). The conversation is saved with the file in your library.

Make an exam and take it in the terminal. Questions come from every part of the file, are checked before you see them (four different options, one right answer, no repeats), and are saved as `exam.md` with an answer key:

```bash
najizni exam lecture.mp4                   # 10 questions, multiple choice and short answer
najizni exam lecture.mp4 --count 20 --type mcq --level hard
najizni exam lecture.mp4 --new             # new questions
najizni exam lecture.mp4 --no-quiz         # only save exam.md, e.g. to print it
```

Your library, organized by subject:

```bash
najizni library                            # subjects and how many files each has
najizni library History                    # the files in one subject and what is ready
najizni subject add Physics                # also: subject rename OLD NEW, subject delete NAME
najizni move lecture.mp4 Physics           # move a file to another subject
```

Files without a subject go to *Unsorted*. Removing a file from the library never deletes your original recording.

Results (transcript as .txt/.srt, summary as Markdown) are saved in your Najizni data folder, shown by the setup check. Press Ctrl+C at any time: running the same command again continues where it stopped.

#### 5. Open the desktop app

```bash
najizni-app            # the app
najizni-app --demo     # sample files and running jobs, to look around without models
najizni-app --setup    # the first-run screen again (checks and model downloads)
```

On the first start the app checks your computer and offers to download the models, with a progress bar.

The app has a section for each tool (Transcribe, Summarize, Chat, Exam), a Library sorted by subject, and Settings. Long jobs run in the background, so you can transcribe one file while you chat with another. The interface is in English and Arabic: Arabic switches the whole layout to right-to-left.

On Linux, the file dialog needs `zenity` (`sudo apt install zenity` on Ubuntu and Debian).

## Choosing models

Najizni picks models that fit your computer. You can change them in the app under **Settings › AI models**; the command line uses the same choices.

### Language model

| Program | Address | Notes |
|---|---|---|
| **Ollama** (default) | `http://localhost:11434` | Najizni asks for the recommended models by name (`ollama pull qwen2.5:7b`, `ollama pull bge-m3`). |
| **LM Studio** | `http://localhost:1234/v1` | Start the server in the *Developer* tab and load a chat model and an embedding model. |
| **llama.cpp server** | `http://localhost:8080/v1` | Start `llama-server` with `--embeddings` if you want Chat. |
| **Jan** | `http://localhost:1337/v1` | Turn on the local API server. |

Any other program with an OpenAI-compatible server works too: choose *Another local app*, type its address and press **Connect** to list its models. *Automatic* uses the first chat model and the first embedding model the program reports. Chat needs an embedding model (for example `bge-m3` or `nomic-embed-text`); summaries and exams do not.

With programs other than Ollama, set the context length in the program itself to **16,000 tokens or more**, so long sections are not cut.

**Privacy:** only addresses on your computer or your home network are accepted (`localhost`, `192.168.x.x`, `10.x.x.x`, `*.local`). Online services are refused, so your recordings never leave your computers.

### Whisper (transcription)

| Choice | Size | Download | Speed on a laptop CPU | Accuracy |
|---|---|---|---|---|
| | `tiny` | 75 MB | fastest | rough |
| | `base` | 145 MB | very fast | basic |
| **Fast** | `small` | 480 MB | fast | good |
| **Automatic** with 16 GB RAM | `medium` | 1.5 GB | medium | very good |
| **Balanced** | `large-v3-turbo` | 1.6 GB | medium | close to the best |
| **Best** (Automatic with an NVIDIA GPU) | `large-v3` | 3.1 GB | slow without a GPU | best |

*Advanced* in Settings lists every size. A new size is downloaded the first time it is used. Finished transcripts are kept and the Library shows which size wrote each one; use **Transcribe again** to redo one with the current size. Only multilingual sizes are offered: the English-only (`.en`) and distil models cannot write Arabic.

### From the command line

```bash
najizni models                                   # program, models in use, installed models
najizni transcribe lecture.mp4 --whisper fast    # this run only: fast, balanced, best or a size
najizni summarize lecture.mp4 --model qwen2.5:14b
```

Environment variables override both, for scripts: `NAJIZNI_LLM_ENGINE` (`ollama` or `local_app`), `NAJIZNI_LLM_URL`, `NAJIZNI_LLM_MODEL`, `NAJIZNI_EMBED_MODEL`, `NAJIZNI_WHISPER_MODEL`.

## How it works

```
 Audio / Video                         Text / PDF / Word
      │                                       │
      ▼                                       │
 PyAV ──► 10-minute audio parts               │
      │                                       │
      ▼                                       ▼
 faster-whisper ──► timestamped transcript ◄── text extraction
      │
      ├──► Summary chain ──► summary, key points
      │
      ├──► Chunk + embed ──► Chroma vector store ──► RAG chat (with citations)
      │
      └──► Exam chain ──► validated questions + answers
                 ▲
                 │
      Local LLM (Ollama, LM Studio, llama.cpp...), orchestrated with LangChain
```

- **Speech to text:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper), with models from Hugging Face.
- **Language model:** a quantized open model served by [Ollama](https://ollama.com), or by another local program with an OpenAI-compatible server (LM Studio, llama.cpp, Jan).
- **Orchestration:** [LangChain](https://www.langchain.com/) chains for summaries, retrieval, and exams.
- **Retrieval:** multilingual embeddings plus a local [Chroma](https://www.trychroma.com/) store, so Arabic and English both work.
- **Interface:** a native desktop app built with [Flet](https://flet.dev). See [`docs/ui-design.md`](docs/ui-design.md).

## Repository layout

```
najzny/
├── README.md
├── pyproject.toml
├── src/najizni/        # application code (transcription, summaries, RAG, exams, UI)
├── scripts/            # setup check and the real-model trial run
├── packaging/          # builds the Windows and macOS installers
├── docs/               # install guides and UI design
└── tests/              # automated tests
```

## Roadmap

- [x] **v0.1**: project scaffold, setup check, transcription with resume, text/PDF/Word input
- [x] **v0.2**: section and full summaries (lecture style first)
- [x] **v0.3**: chat over a recording or document (RAG)
- [x] **v0.4**: exam maker
- [x] **v0.5**: desktop UI (Arabic + English), library by subject, background jobs
- [x] **v0.6**: choose the language model (Ollama or another local app) and the Whisper size in Settings
- [ ] **v0.7**: installers for Windows and Apple Silicon Macs (built, being tested; 0.7.1 fixes the Windows window being blocked by Smart App Control); test with real models on macOS, Linux and Windows
- [ ] **v1.0**: first stable release
- [ ] **v2**: AI agent in the chat tab (search, summarize a section, or quiz on a topic), scanned-PDF OCR, meeting speaker labels

## Contributing

Issues and pull requests are welcome. Please open an issue first for large changes.

## License

[MIT](LICENSE)
