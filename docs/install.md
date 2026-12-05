# Installing Najizni

Najizni has installers for **Windows 10/11 (64-bit)** and **Macs with Apple Silicon (M1–M4)**. No Python, git or terminal is needed. On Linux, or to work on the code, install it from source (see the [README](../README.md#installation)).

You also need **Ollama**, a free program that runs the language model on your computer. Najizni helps you get it on its first start.

Requirements: 16 GB of RAM, and about 10 GB of free disk space for the app and its models.

## 1. Download

- **From a release** (once one is published): the [Releases page](https://github.com/MAHDI-ALGHAMDI/NAJZNY/releases). Download `Najizni-Setup-<version>.exe` for Windows or `Najizni-<version>-arm64.dmg` for a Mac.
- **Before the first release:** open the [Installers workflow](https://github.com/MAHDI-ALGHAMDI/NAJZNY/actions/workflows/installers.yml), click the newest run with a green check, and download **Najizni-Windows** or **Najizni-macOS** under *Artifacts* (you need to be signed in to GitHub). Each one is a zip with the installer inside; unzip it first.

The installers are about 200–250 MB. Installed, the app takes about 600 MB, plus the models it downloads on first use.

## 2. Install

### Windows

1. Double-click `Najizni-Setup-<version>.exe`.
2. **Windows protected your PC** appears, because the installer is not signed yet. Click **More info**, then **Run anyway**. This is needed once.
3. Choose English or العربية, then follow the steps. No administrator password is asked: Najizni installs for your user only, in `%LOCALAPPDATA%\Programs\Najizni`.
4. Najizni is in the Start menu (and on the desktop, if you ticked that box).

#### Windows, without the setup (portable)

Use this if Windows blocks the setup program itself, for example with "Part of this app has been blocked" and an error about `Najizni-Setup-….tmp`.

1. Download `Najizni-<version>-windows-portable.zip` (**Najizni-Windows-portable** under *Artifacts*).
2. Right-click the zip › **Properties**. If there is an **Unblock** box at the bottom, tick it and click **OK**.
3. Right-click the zip › **Extract All…**, and extract it to a folder of your own, such as `Documents`.
4. Open the `Najizni` folder and double-click **Najizni.exe**. To find it again easily, right-click it › **Show more options** › **Pin to Start**.

To remove it, delete the folder.

### macOS

1. Double-click `Najizni-<version>-arm64.dmg`, then drag **Najizni** onto **Applications**.
2. Open Applications, then **right-click (or Control-click) Najizni and choose Open**. macOS says it cannot check the app for malicious software, because it is not signed with an Apple Developer account yet. Click **Open**. This is needed once; after that, open it as usual.
   - On macOS 15 (Sequoia) and later, if there is no Open button: try to open it once, then go to **System Settings › Privacy & Security**, scroll down, click **Open Anyway** next to Najizni, and confirm.
3. You can eject the disk image and delete the `.dmg`.

## 3. First start

Najizni opens on a setup screen:

1. **Language:** English or العربية. The whole layout follows it (Arabic is right-to-left).
2. **This computer:** your RAM and GPU, and the models chosen to fit them.
3. **Checks:** if Ollama is missing, press **Get Ollama**. It opens Ollama's download page: install it, open it, then press **Check again** in Najizni.
4. **Download models:** downloads the chat model and the search model through Ollama, and the Whisper model for transcription. That is several GB, so it takes a while; progress is shown.
5. **Continue.** You can come back to this screen from **Settings › Run first-time setup again**.

The first start also unpacks the app window, which takes a few seconds.

## Where your files are

Your library (recordings, transcripts, summaries, exams), settings and the Whisper models are kept in:

- **Windows:** `%APPDATA%\Najizni`
- **macOS:** `~/Library/Application Support/Najizni`

**Settings** shows the exact folder. The app's log, useful when reporting a problem, is in its `logs` folder (`najizni.log`). Ollama keeps its own models in its own folder.

## Updating

Install the new version over the old one. Your library and settings are kept.

## Uninstalling

- **Windows:** **Settings › Apps › Installed apps › Najizni › Uninstall**. At the end it asks whether to also delete your files (library and Whisper models); choose **No** to keep them for a later install.
- **macOS:** drag **Najizni** from Applications to the Bin. To also delete your files, delete `~/Library/Application Support/Najizni`.

Najizni also leaves a copy of its window program in `.flet/client` in your home folder (about 100 MB). You can delete that folder too.

Ollama is a separate program. Uninstall it on its own if you no longer need it.

## Windows blocked Najizni

If Najizni says that Windows blocked part of it from starting, or nothing opens at all, it was most likely **Smart App Control**. This is a Windows 11 feature (**Windows Security › App & browser control › Smart App Control**) that only lets apps run if they are digitally signed or already well known.

- **Najizni 0.7.0** changed the name and icon of its window program, which removed that program's signature, so Smart App Control blocked it. **Version 0.7.1 and later** keep the window program exactly as its makers signed it. Install the newest version over the old one.
- Najizni itself is not signed yet. Signing is planned, so that Smart App Control trusts every part of it.
- If it is still blocked, there is not much Najizni can do until it is signed. Turning Smart App Control off is your own decision. On some Windows versions it cannot be turned back on without reinstalling Windows, so we don't ask you to do that.
- On a work or school computer, the rule may come from your IT department. Ask them to allow Najizni.

## Something went wrong?

Open an [issue](https://github.com/MAHDI-ALGHAMDI/NAJZNY/issues) with your system, what you did, what happened, and the end of `najizni.log`. Don't include your recordings or their text.
