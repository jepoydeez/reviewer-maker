"""Starts Reviewer Maker. Run with:  py app.py   (the installed app runs the same file)"""
import logging, os, sys, threading, time, traceback, webbrowser

NAME = "Reviewer Maker"
WIN = sys.platform == "win32"
_mutex = None


def only_one():
    """False if the app is already open. Two copies would write to the same decks. The installer looks for the same mark."""
    global _mutex
    if not WIN or "REVIEWER_DATA" in os.environ:
        return True
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    _mutex = k.CreateMutexW(None, False, "ReviewerMakerIsOpen")
    if ctypes.get_last_error() != 183:
        return True
    u = ctypes.windll.user32
    w = u.FindWindowW(None, NAME)
    if w:
        u.ShowWindow(w, 9)
        u.SetForegroundWindow(w)
    return False


def has_webview2():
    """Whether Windows has the part that draws the app's window. Windows 11 always does."""
    if not WIN:
        return True
    import winreg
    guid = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + guid), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + guid), (winreg.HKEY_CURRENT_USER, "Software\\" + guid)):
        try:
            with winreg.OpenKey(root, path) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def main():
    from werkzeug.serving import make_server
    from rm.server import make_app
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app = make_app()
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    url = f"http://127.0.0.1:{srv.server_port}/?k={app.token}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    done = threading.Event()
    app.quit = done.set
    if "--browser" not in sys.argv and has_webview2():
        try:
            import webview
            w = webview.create_window(NAME, url, width=1240, height=820, min_size=(760, 560))
            app.quit = lambda: (done.set(), w.destroy())

            def pick():
                got = w.create_file_dialog(webview.FileDialog.FOLDER)
                return got[0] if got else None
            app.pick_folder = pick
            webview.start()
            app.db.checkpoint()
            return
        except Exception as e:
            if done.is_set():
                return
            app.quit, app.pick_folder = done.set, None
            print("The app window could not open, so your browser will be used instead.", e)
    webbrowser.open(url)
    print("Reviewer Maker is running. It stops by itself about 5 minutes after you close its browser tab.\n" + url)
    while not done.is_set() and (time.time() - app.last_seen < 300 or app.jobs.busy()):
        done.wait(5)
    app.db.checkpoint()


def report():
    """The app normally runs without a console, so problems at startup need a message box."""
    text = traceback.format_exc()
    print(text)
    try:
        from rm.db import data_dir
        (data_dir() / "startup-error.txt").write_text(text, encoding="utf-8")
    except Exception:
        pass
    if WIN:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "Reviewer Maker could not start.\n\n" + text[-900:], NAME, 0x10)


if __name__ == "__main__":
    if sys.stdout is None:                          # the installed app has no console to print to
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if "--selftest" in sys.argv:
        from rm import selftest
        sys.exit(selftest.run(sys.argv[sys.argv.index("--selftest") + 1:]))
    if only_one():
        try:
            main()
        except Exception:
            report()
            sys.exit(1)
        finally:
            from rm import ai
            ai.stop_own()
