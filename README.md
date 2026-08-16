# mediafire

Mediafire API terminal upload Manager

![screenshot](screenshot.png)

## About

Interactive terminal tool to upload files to MediaFire using the official
[MediaFire SDK](https://pypi.org/project/mediafire/). It is built on top of
`MediaFireUploader`, so the SDK handles the whole flow: duplicate detection,
resumable uploads and the `upload/check` → `upload/resumable` → `upload/poll`
sequence.

## Requirements

- Python 3.7+
- [`mediafire`](https://pypi.org/project/mediafire/) SDK
- [`colorama`](https://pypi.org/project/colorama/)

## Installation

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Configuration

Copy the template and fill in your MediaFire credentials:

```bash
cp config.example.json config.json
```

| Key          | Description                                    |
|--------------|------------------------------------------------|
| `email`      | Your MediaFire account email                   |
| `password`   | Your MediaFire account password                |
| `folder_key` | Optional target folder key (empty = My Files)  |

> `config.json` contains your password and is ignored by git. Never commit
> it.

## Usage

```bash
python main.py
```

Menu options:

1. **Upload File** — enter the path to the file you want to upload
2. **View Upload History** — list previous uploads from `upload_log.json`
3. **Search Upload History** — filter previous uploads by filename
4. **Exit**

## Upload progress

Uploads show live progress split into phases, with percentage, bytes
transferred, transfer speed and an estimated time of arrival:

```
Computing hash  100.0% [████████████████████████] 20.00 GB/20.00 GB
Hashing units   100.0% [████████████████████████] 20.00 GB/20.00 GB
Uploading        42.3% [██████████░░░░░░░░░░░░░░] 8.46 GB/20.00 GB | 5.2 MB/s | ETA 0:37:04
Finalizing     100.0% [████████████████████████]
```

- **Computing hash** — SHA-256 of the whole file (local read, fast)
- **Hashing units** — per-unit hashes for resumable uploads (files larger
  than 4 MiB)
- **Uploading** — the real upload: percentage, bytes, speed and ETA
- **Finalizing** — MediaFire is processing the uploaded units

The progress bar is rendered only when stdout is a terminal, so piped
output stays clean.

## Upload history

Every upload is recorded in `upload_log.json` (filename, size, timestamp,
quickkey and download URL). This file is runtime state and is also ignored
by git.
