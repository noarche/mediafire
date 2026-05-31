#!/usr/bin/env python3

import json
import os
import sys
from pathlib import Path
from datetime import datetime

from mediafire.client import MediaFireApi, MediaFireUploader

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

            result = uploader.upload(
                fh,
                path.name,
                folder_key=folder_key or None
            )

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