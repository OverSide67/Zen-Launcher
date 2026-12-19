"""HTTP downloads with retries, SHA-1 verification and a parallel worker pool."""
from __future__ import annotations

import hashlib
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from . import __version__

USER_AGENT = f"ZenLauncher/{__version__}"
TIMEOUT = 30
CHUNK = 1 << 16
RETRY_DELAY = 0.4  # seconds, multiplied by the attempt number

ProgressFn = Callable[[int, int], None]


class DownloadError(Exception):
    pass


class Cancelled(Exception):
    pass


@dataclass(frozen=True)
class Task:
    url: str
    dest: Path
    sha1: str | None = None
    size: int | None = None


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def is_valid(path: Path, sha1: str | None, size: int | None, deep: bool = False) -> bool:
    """Is the cached file usable?

    When the size is known a size match is enough (fast); ``deep=True`` always
    re-hashes. Without a size the SHA-1 is checked. With neither, existence counts.
    """
    try:
        st = path.stat()
    except OSError:
        return False
    if size is not None and st.st_size != size:
        return False
    if sha1 and (deep or size is None):
        return sha1_file(path) == sha1.lower()
    return True


def _open(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=TIMEOUT)


def _is_fatal(exc: BaseException) -> bool:
    # A 4xx (other than "too many requests") will not fix itself on retry.
    return isinstance(exc, urllib.error.HTTPError) and 400 <= exc.code < 500 and exc.code != 429


def fetch_bytes(url: str, retries: int = 3) -> bytes:
    last: BaseException | None = None
    for attempt in range(retries):
        try:
            with _open(url) as r:
                return r.read()
        except (urllib.error.URLError, OSError) as e:
            last = e
            if _is_fatal(e):
                break
            time.sleep(RETRY_DELAY * (attempt + 1))
    raise DownloadError(f"Failed to fetch {url}: {last}")


def download_one(task: Task, retries: int = 3, deep: bool = False) -> bool:
    """Download one file atomically. Returns False if the cached copy was fine."""
    if is_valid(task.dest, task.sha1, task.size, deep):
        return False
    task.dest.parent.mkdir(parents=True, exist_ok=True)
    part = task.dest.with_name(task.dest.name + ".part")
    last: BaseException | None = None
    for attempt in range(retries):
        try:
            h = hashlib.sha1()
            total = 0
            with _open(task.url) as r, open(part, "wb") as f:
                while chunk := r.read(CHUNK):
                    f.write(chunk)
                    h.update(chunk)
                    total += len(chunk)
            if task.size is not None and total != task.size:
                raise DownloadError(f"size mismatch ({total} != {task.size})")
            if task.sha1 and h.hexdigest() != task.sha1.lower():
                raise DownloadError("SHA-1 mismatch")
            os.replace(part, task.dest)
            return True
        except (urllib.error.URLError, OSError, DownloadError) as e:
            last = e
            if _is_fatal(e):
                break
            time.sleep(RETRY_DELAY * (attempt + 1))
    part.unlink(missing_ok=True)
    raise DownloadError(f"{task.url}: {last}")


def download_all(
    tasks: Iterable[Task],
    progress: ProgressFn | None = None,
    workers: int = 8,
    cancel: threading.Event | None = None,
    deep: bool = False,
) -> int:
    """Download every task that is not already cached. Returns the number fetched."""
    unique: dict[Path, Task] = {}
    for t in tasks:
        unique.setdefault(t.dest, t)
    pending = [t for t in unique.values() if not is_valid(t.dest, t.sha1, t.size, deep)]
    total = len(pending)
    if progress:
        progress(0, total)
    if not pending:
        return 0

    lock = threading.Lock()
    done = 0

    def work(t: Task) -> None:
        nonlocal done
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        download_one(t, deep=deep)
        with lock:
            done += 1
            if progress:
                progress(done, total)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(work, t) for t in pending]
        try:
            for fut in as_completed(futures):
                fut.result()
        except BaseException:
            for fut in futures:
                fut.cancel()
            raise
    return total
