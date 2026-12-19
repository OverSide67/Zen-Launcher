"""HTTP и многопоточный загрузчик с проверкой SHA-1, повторами и отменой."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

UA = "ZenLauncher/0.2 (+https://github.com/OverSide67/Zen-Launcher)"


class Cancelled(Exception):
    pass


class DownloadError(Exception):
    pass


@dataclass
class Job:
    url: str
    path: Path
    sha1: Optional[str] = None
    size: int = 0
    executable: bool = False
    check_hash: bool = True  # для ассетов имя файла и есть хэш, пересчитывать его каждый запуск незачем


def fetch_json(url: str, timeout: int = 20, retries: int = 3):
    err = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(0.5 * (i + 1))
    raise DownloadError(f"{url}: {err}")


def sha1_of(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _valid(job: Job) -> bool:
    try:
        st = job.path.stat()
    except OSError:
        return False
    if job.size and st.st_size != job.size:
        return False
    if job.sha1 and job.check_hash:
        return sha1_of(job.path) == job.sha1
    return True


def _fetch(job: Job, aborted: Callable[[], bool], add: Callable[[int], None]) -> None:
    job.path.parent.mkdir(parents=True, exist_ok=True)
    tmp = job.path.with_name(job.path.name + ".part")
    last: Exception | None = None
    for attempt in range(3):
        if aborted():
            raise Cancelled()
        got = 0
        try:
            h = hashlib.sha1()
            req = urllib.request.Request(job.url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 16):
                    if aborted():
                        raise Cancelled()
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    add(len(chunk))
            if job.sha1 and h.hexdigest() != job.sha1:
                raise IOError("SHA-1 не совпал")
            os.replace(tmp, job.path)
            if job.executable:
                os.chmod(job.path, 0o755)
            return
        except Cancelled:
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            add(-got)
            time.sleep(0.5 * (attempt + 1))
    raise DownloadError(f"{job.url}: {last}")


def download_all(jobs, on_progress: Callable[[int, int], None] | None = None,
                 cancel: threading.Event | None = None, workers: int = 16) -> None:
    cancel = cancel or threading.Event()
    pending = [j for j in jobs if not _valid(j)]
    if not pending:
        if on_progress:
            on_progress(1, 1)
        return
    total = sum(j.size for j in pending) or len(pending)
    done = [0]
    lock = threading.Lock()
    stop = threading.Event()
    first_error: list[Exception] = []

    def aborted() -> bool:
        return cancel.is_set() or stop.is_set()

    def add(n: int) -> None:
        with lock:
            done[0] += n
            if on_progress:
                on_progress(min(max(done[0], 0), total), total)

    def run(job: Job) -> None:
        try:
            _fetch(job, aborted, add)
        except Cancelled:
            raise
        except Exception as e:  # noqa: BLE001
            with lock:
                first_error.append(e)
            stop.set()
            raise

    with ThreadPoolExecutor(max_workers=min(workers, len(pending))) as ex:
        futs = [ex.submit(run, j) for j in pending]
        wait(futs)
    if first_error:
        raise first_error[0]
    if cancel.is_set():
        raise Cancelled()
