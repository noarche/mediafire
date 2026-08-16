#!/usr/bin/env python3

import io
import json
import os
import sys
import time
from pathlib import Path
from datetime import datetime

from mediafire.client import MediaFireApi, MediaFireUploader
from mediafire.uploader import UPLOAD_SIMPLE_LIMIT_BYTES

from colorama import init, Fore, Style

init(autoreset=True)

CONFIG_FILE = "config.json"
LOG_FILE = "upload_log.json"

# --------------------------------------------------
# Theme
# --------------------------------------------------

TITLE = Fore.CYAN + Style.BRIGHT
SUCCESS = Fore.GREEN + Style.BRIGHT
ERROR = Fore.RED + Style.BRIGHT
WARNING = Fore.YELLOW + Style.BRIGHT
INFO = Fore.BLUE + Style.BRIGHT
MENU = Fore.MAGENTA + Style.BRIGHT
VALUE = Fore.WHITE + Style.BRIGHT
URL = Fore.CYAN + Style.BRIGHT

LINE = Fore.BLUE + Style.BRIGHT + "═" * 80
SUBLINE = Fore.BLUE + "─" * 80


# --------------------------------------------------
# Banner
# --------------------------------------------------

def banner():
    print(
        Fore.CYAN + Style.BRIGHT +
r"""
███╗   ███╗███████╗██████╗ ██╗ █████╗ ███████╗██╗██████╗ ███████╗
████╗ ████║██╔════╝██╔══██╗██║██╔══██╗██╔════╝██║██╔══██╗██╔════╝
██╔████╔██║█████╗  ██║  ██║██║███████║█████╗  ██║██████╔╝█████╗
██║╚██╔╝██║██╔══╝  ██║  ██║██║██╔══██║██╔══╝  ██║██╔══██╗██╔══╝
██║ ╚═╝ ██║███████╗██████╔╝██║██║  ██║██║     ██║██║  ██║███████╗
╚═╝     ╚═╝╚══════╝╚═════╝ ╚═╝╚═╝  ╚═╝╚═╝     ╚═╝╚═╝  ╚═╝╚══════╝

                     MediaFire Upload Manager
"""
    )


# --------------------------------------------------
# Helpers
# --------------------------------------------------

def human_size(size_bytes):
    units = ["B", "KB", "MB", "GB", "TB"]

    size = float(size_bytes)

    for unit in units:
        if size < 1024:
            return f"{size:.2f} {unit}"
        size /= 1024

    return f"{size:.2f} PB"


def days_old(timestamp):
    uploaded = datetime.fromisoformat(timestamp)
    return (datetime.now() - uploaded).days


def load_json(path, default):
    if not os.path.exists(path):
        return default

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)


# --------------------------------------------------
# Progress
# --------------------------------------------------

class ProgressFile(io.IOBase):
    """File-like wrapper that reports read progress: %, speed and ETA.

    Wraps the file handle passed to MediaFireUploader.upload() so every
    read (hash passes and the actual upload) is counted and rendered as a
    single-line progress bar. Phases are derived from the number of
    full-file sweeps: pass 1 hashes the file, pass 2 hashes the upload
    units (resumable only) and the remaining pass is the real upload.

    Deliberately raises io.UnsupportedOperation from fileno() so
    mediafire's SubsetIO re-uses this wrapper instead of dup'ing the raw
    descriptor, which would bypass progress counting.
    """

    BAR_WIDTH = 24
    UPDATE_INTERVAL = 0.2
    SPEED_WINDOW = 1.0

    def __init__(self, fh, total_size):
        self._fh = fh
        self.size = total_size
        self.len = total_size          # requests super_len() hook
        self._passes = 0
        self._count = 0
        self._phase = ""
        self._active = False
        self._done = False
        self._rendered_any = False
        self._last_render = 0.0
        self._last_bytes = 0
        self._last_time = 0.0
        self._speed = 0.0
        self._tty = sys.stdout.isatty()

    # -- phase bookkeeping -------------------------------------------

    def _phase_for_pass(self, number):
        if number == 1:
            return "Computing hash"
        if number == 2 and self.size > UPLOAD_SIMPLE_LIMIT_BYTES:
            return "Hashing units"
        return "Uploading"

    def _start_pass(self):
        self._passes += 1
        self._count = 0
        self._phase = self._phase_for_pass(self._passes)
        self._last_bytes = 0
        self._last_time = time.monotonic()
        self._speed = 0.0
        self._active = True

    def _advance(self, amount):
        if amount <= 0:
            return
        if not self._active:
            self._start_pass()
        self._count += amount
        # Force the final render so 100% / Finalizing always shows even
        # when the last read lands inside the throttle window.
        self._render(force=self._count >= self.size)

    # -- rendering ----------------------------------------------------

    @staticmethod
    def _format_eta(seconds):
        seconds = int(max(0, seconds))
        hours, remainder = divmod(seconds, 3600)
        minutes, secs = divmod(remainder, 60)
        return f"{hours}:{minutes:02d}:{secs:02d}"

    def _render(self, force=False):
        now = time.monotonic()

        if now - self._last_time >= self.SPEED_WINDOW:
            delta = self._count - self._last_bytes
            if delta >= 0:
                instant = delta / (now - self._last_time)
                if self._speed == 0:
                    self._speed = instant
                else:
                    self._speed = self._speed * 0.6 + instant * 0.4
            self._last_bytes = self._count
            self._last_time = now

        if not self._tty or (
            not force
            and now - self._last_render < self.UPDATE_INTERVAL
            and not self._done
        ):
            return

        pct = min(100.0, self._count * 100.0 / self.size) if self.size else 100.0
        filled = int(round(pct / 100.0 * self.BAR_WIDTH))
        bar = "█" * filled + "░" * (self.BAR_WIDTH - filled)

        line = (
            f"\r{INFO}{self._phase:16s} {VALUE}{pct:5.1f}% "
            f"{INFO}[{SUCCESS}{bar}{INFO}] "
            f"{VALUE}{human_size(self._count)}{INFO}/{VALUE}{human_size(self.size)}"
        )

        if self._phase == "Uploading" and self._speed > 0:
            eta = (self.size - self._count) / self._speed
            line += (
                f" {INFO}| {VALUE}{human_size(self._speed)}/s"
                f" {INFO}| ETA {VALUE}{self._format_eta(eta)}"
            )
        elif self._speed > 0:
            line += f" {INFO}| {VALUE}{human_size(self._speed)}/s"

        sys.stdout.write(line)
        sys.stdout.flush()
        self._rendered_any = True
        self._last_render = now

        if self._phase == "Uploading" and pct >= 100.0:
            self._phase = "Finalizing"
            self._done = True
            sys.stdout.write(
                f"\r{INFO}Finalizing     {VALUE}{pct:5.1f}% "
                f"{INFO}[{SUCCESS}{'█' * self.BAR_WIDTH}{INFO}]"
            )
            sys.stdout.flush()

    def finish(self):
        """Clear the progress line after the upload finishes or fails."""
        if self._tty and self._rendered_any:
            sys.stdout.write(Style.RESET_ALL + "\r" + " " * 120 + "\r")
            sys.stdout.flush()

    # -- file-like interface ------------------------------------------

    def read(self, size=-1):
        data = self._fh.read(size)
        if data:
            self._advance(len(data))
        return data

    def readinto(self, buffer):
        count = self._fh.readinto(buffer)
        if count:
            self._advance(count)
        return count

    def seek(self, offset, whence=io.SEEK_SET):
        if (
            self._active
            and self._count >= self.size
            and whence == io.SEEK_SET
            and offset <= 0
        ):
            # A full-file sweep just finished; the next sweep starts here.
            self._start_pass()
        return self._fh.seek(offset, whence)

    def tell(self):
        return self._fh.tell()

    def fileno(self):
        # Force SubsetIO to re-use this wrapper instead of dup'ing the
        # raw descriptor, otherwise upload reads bypass progress.
        raise io.UnsupportedOperation("progress wrapper hides fileno")

    def readable(self):
        return True

    def seekable(self):
        return True

    def writable(self):
        return False

    def close(self):
        return self._fh.close()


# --------------------------------------------------
# Config
# --------------------------------------------------

def load_config():
    cfg = load_json(CONFIG_FILE, None)

    if not cfg:
        print(ERROR + f"\nMissing {CONFIG_FILE}")
        sys.exit(1)

    return cfg


# --------------------------------------------------
# MediaFire
# --------------------------------------------------

def authenticate(email, password):
    api = MediaFireApi()

    session = api.user_get_session_token(
        email=email,
        password=password,
        app_id="42511"
    )

    api.session = session

    return api


def get_download_url(api, quickkey):
    try:
        response = api.file_get_links(quickkey)

        if (
            isinstance(response, dict)
            and "links" in response
            and response["links"]
        ):
            return response["links"][0].get("normal_download")

    except Exception:
        pass

    return ""


# --------------------------------------------------
# Logging
# --------------------------------------------------

def add_log_entry(entry):
    data = load_json(LOG_FILE, [])

    data.insert(0, entry)

    save_json(LOG_FILE, data)


def view_log():
    entries = load_json(LOG_FILE, [])

    if not entries:
        print(WARNING + "\nNo uploads found.\n")
        return

    print("\n" + LINE)
    print(TITLE + "UPLOAD HISTORY")
    print(LINE)

    for index, item in enumerate(entries, start=1):

        age = days_old(item["timestamp"])

        if age == 0:
            age_color = SUCCESS
        elif age < 30:
            age_color = WARNING
        else:
            age_color = ERROR

        print(
            MENU +
            f"\n[{index}] " +
            VALUE +
            item["filename"]
        )

        print(INFO + "Size      : " + VALUE + item["size_human"])
        print(INFO + "Uploaded  : " + VALUE + item["timestamp"])
        print(INFO + "Age       : " + age_color + f"{age} day(s)")
        print(INFO + "QuickKey  : " + VALUE + item["quickkey"])
        print(INFO + "URL       : " + URL + item["url"])

        print(SUBLINE)

    print()


def search_log():
    entries = load_json(LOG_FILE, [])

    if not entries:
        print(WARNING + "\nNo uploads found.\n")
        return

    term = input(
        MENU + "\nSearch filename: "
    ).strip().lower()

    matches = [
        x for x in entries
        if term in x["filename"].lower()
    ]

    if not matches:
        print(ERROR + "\nNo matches found.\n")
        return

    print()

    for item in matches:

        age = days_old(item["timestamp"])

        print(SUBLINE)

        print(INFO + "Filename  : " + VALUE + item["filename"])
        print(INFO + "Size      : " + VALUE + item["size_human"])
        print(INFO + "Uploaded  : " + VALUE + item["timestamp"])
        print(INFO + "Age       : " + VALUE + f"{age} day(s)")
        print(INFO + "QuickKey  : " + VALUE + item["quickkey"])
        print(INFO + "URL       : " + URL + item["url"])

    print()


# --------------------------------------------------
# Upload
# --------------------------------------------------

def upload_file(api, filepath, folder_key):

    path = Path(filepath)

    if not path.exists():
        print(ERROR + "\nFile not found.\n")
        return

    filesize = path.stat().st_size

    uploader = MediaFireUploader(api)

    print(
        SUCCESS +
        "\n⬆ Uploading: " +
        VALUE +
        path.name +
        "\n"
    )

    try:

        with open(path, "rb") as fh:

            progress = ProgressFile(fh, filesize)

            try:
                result = uploader.upload(
                    progress,
                    path.name,
                    folder_key=folder_key or None
                )
            finally:
                progress.finish()

    except Exception as e:
        print(ERROR + f"\nUpload failed:\n{e}\n")
        return

    quickkey = getattr(result, "quickkey", "")

    url = ""

    if quickkey:
        url = get_download_url(api, quickkey)

    timestamp = datetime.now().isoformat(
        sep=" ",
        timespec="seconds"
    )

    log_entry = {
        "filename": path.name,
        "size_bytes": filesize,
        "size_human": human_size(filesize),
        "timestamp": timestamp,
        "quickkey": quickkey,
        "url": url
    }

    add_log_entry(log_entry)

    print("\n" + LINE)
    print(SUCCESS + "UPLOAD COMPLETE")
    print(LINE)

    print(INFO + "Filename : " + VALUE + path.name)
    print(INFO + "Size     : " + VALUE + human_size(filesize))
    print(INFO + "QuickKey : " + VALUE + quickkey)
    print(INFO + "URL      : " + URL + url)

    print(LINE)
    print()


# --------------------------------------------------
# Menu
# --------------------------------------------------

def menu():

    banner()

    cfg = load_config()

    print(INFO + "\n● Connecting to MediaFire...")

    api = authenticate(
        cfg["email"],
        cfg["password"]
    )

    print(SUCCESS + "✔ Connected successfully.\n")

    folder_key = cfg.get("folder_key", "")

    while True:

        print(Fore.BLUE + Style.BRIGHT + "═" * 50)
        print(TITLE + "MediaFire Uploader")
        print(Fore.BLUE + Style.BRIGHT + "═" * 50)

        print(MENU + "[1] " + VALUE + "Upload File")
        print(MENU + "[2] " + VALUE + "View Upload History")
        print(MENU + "[3] " + VALUE + "Search Upload History")
        print(MENU + "[4] " + VALUE + "Exit")

        print(Fore.BLUE + Style.BRIGHT + "═" * 50)

        choice = input(
            MENU + "\nSelect: " + VALUE
        ).strip()

        if choice == "1":

            filepath = input(
                INFO +
                "\nEnter file path:\n" +
                VALUE +
                "> "
            ).strip().strip('"')

            upload_file(
                api,
                filepath,
                folder_key
            )

        elif choice == "2":
            view_log()

        elif choice == "3":
            search_log()

        elif choice == "4":
            print(SUCCESS + "\nGoodbye.\n")
            break

        else:
            print(ERROR + "\nInvalid selection.\n")


# --------------------------------------------------
# Main
# --------------------------------------------------

if __name__ == "__main__":

    try:
        menu()

    except KeyboardInterrupt:
        print(
            WARNING +
            "\n\nInterrupted by user.\n"
        )
