"""The installed app's entry point (PyInstaller runs this file)."""

import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()

    from najizni.ui.app import main

    main()
