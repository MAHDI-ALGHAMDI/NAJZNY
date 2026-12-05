# Testing Najizni on your computer

Najizni's automated tests use stand-in models. This guide runs it with the **real** models on Windows or macOS, and ends with a report you can paste into a chat or an issue to get help.

It takes about 30–60 minutes the first time, mostly downloads (about 7 GB).

You need:
- 16 GB of RAM and about 10 GB of free disk space;
- a **short recording, 3–5 minutes**, in Arabic or English. A voice memo from your phone or part of a lecture is fine; a short file keeps the test quick.

## 1. Install the tools

| | Windows (PowerShell) | macOS (Terminal) |
|---|---|---|
| Python 3.12 | `winget install Python.Python.3.12`, or the installer from [python.org](https://www.python.org/downloads/) with **"Add python.exe to PATH"** ticked | [python.org](https://www.python.org/downloads/) installer, or `brew install python@3.12` |
| Git | `winget install Git.Git` | `xcode-select --install` (or `brew install git`) |
| Ollama | `winget install Ollama.Ollama`, or [ollama.com/download](https://ollama.com/download) | [ollama.com/download](https://ollama.com/download), then open the Ollama app once |

Close and reopen the terminal after installing, so the new commands are found.

## 2. Get Najizni

Until pull request #1 is merged, the code is on the `claude/najizni-scaffold` branch:

```bash
git clone -b claude/najizni-scaffold https://github.com/MAHDI-ALGHAMDI/NAJZNY.git najzny
cd najzny
```

Once it is merged, leave out `-b claude/najizni-scaffold`.

## 3. Install it in its own environment

**Windows (PowerShell):**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

If PowerShell says running scripts is disabled, run this once, then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

**macOS (Terminal):**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .
```

The prompt now starts with `(.venv)`. Activate it again each time you open a new terminal.

## 4. Download the models

```bash
ollama pull qwen2.5:7b      # the chat model, about 4.7 GB
ollama pull bge-m3          # for Chat, about 1.2 GB
python scripts/setup.py     # checks everything and says what is missing
```

`setup.py` also shows which Whisper size your computer gets (`medium` on 16 GB). Whisper is downloaded the first time you transcribe, about 1.5 GB.

## 5. Run the trial

```bash
python scripts/try_real.py path/to/short-recording.mp3
```

It transcribes the recording, then summarizes it, asks two questions about it, and makes a 5-question exam. It then does the same with a short Arabic text that is built in. Each step is timed, and a failure is written down before moving on to the next step.

At the end it saves **`najizni-report.md`** in the current folder. Open it, check it, then paste it into the chat.

The report holds your computer's details (system, RAM, GPU, Python and package versions), the result of each step, and short samples of the transcript, summary and answers. **To leave your file's text out**, add `--no-content`:

```bash
python scripts/try_real.py path/to/short-recording.mp3 --no-content
```

Other options:
- `--whisper fast`: try a smaller Whisper, or `balanced` / `best`;
- `--model llama3.1:8b`: another chat model;
- no file at all: only the built-in text.

## 6. Try the app

```bash
najizni-app
```

The first start downloads the app window (a few seconds). Please check, and note anything that looks wrong:

- [ ] **Add files** opens your system's file dialog, and the file appears in the job list with progress.
- [ ] **Pause** and **Resume** a transcription; closing and reopening the app also resumes it.
- [ ] Switch to **Arabic** with the language button: the sidebar moves to the right and all text is Arabic.
- [ ] **Summarize**, **Chat** and **Exam** work on the file you added.
- [ ] **Settings › AI models**: **Connect** lists your Ollama models. Change the Whisper size, then use **Transcribe again** in the Library.
- [ ] Dark theme (moon button) looks right.

Screenshots of anything odd help a lot.

## Using LM Studio instead of Ollama

1. In LM Studio, download a chat model (for example *Qwen2.5 7B Instruct*) and an embedding model (for example *bge-m3* or *nomic-embed-text*).
2. In the **Developer** tab, start the server, and set the context length of the chat model to **16,000 or more**.
3. In Najizni, go to **Settings › AI models**, choose **Another local app**, then **LM Studio**, then press **Connect**.
4. Run the trial again. The report shows "Model program: LM Studio".

## Known differences between computers

- **Apple Silicon (M1–M4):** Whisper runs on the CPU; Apple's GPU is not used by faster-whisper. `medium` takes roughly as long as the recording, and **Fast** (`small`) is quicker. Ollama does use the GPU, so summaries are quick.
- **Windows with an NVIDIA GPU:** Najizni picks `large-v3` on the GPU. That needs NVIDIA's CUDA 12 and cuDNN 9 libraries. Without them, Najizni switches to the CPU by itself, so the transcription still finishes, only more slowly. In that case the report shows "on cpu" next to the Whisper size; say so in the chat.
- **Windows, "DLL load failed" when transcribing:** install the [Microsoft Visual C++ Redistributable](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist) (x64), then try again.
- **Slow first summary:** Ollama loads the model into memory the first time, which can take a minute.
