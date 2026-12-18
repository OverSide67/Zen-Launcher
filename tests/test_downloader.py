import hashlib
import threading

import pytest

from zen_launcher.downloader import Cancelled, DownloadError, Task, download_all, download_one, is_valid


def make_src(tmp_path, name, data):
    p = tmp_path / "src" / name
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_bytes(data)
    return p.as_uri(), hashlib.sha1(data).hexdigest()


def test_download_verifies_and_caches(tmp_path):
    url, sha = make_src(tmp_path, "a.bin", b"hello")
    dest = tmp_path / "out" / "a.bin"
    assert download_one(Task(url, dest, sha, 5)) is True
    assert dest.read_bytes() == b"hello" and not dest.with_name("a.bin.part").exists()
    assert download_one(Task(url, dest, sha, 5)) is False


def test_bad_hash_rejected_and_nothing_left_behind(tmp_path):
    url, _ = make_src(tmp_path, "a.bin", b"hello")
    dest = tmp_path / "out" / "a.bin"
    with pytest.raises(DownloadError):
        download_one(Task(url, dest, "0" * 40, 5), retries=2)
    assert not dest.exists() and not dest.with_name("a.bin.part").exists()


def test_corrupt_cache_is_replaced(tmp_path):
    url, sha = make_src(tmp_path, "a.bin", b"hello")
    dest = tmp_path / "a.bin"
    dest.write_bytes(b"xx")
    assert not is_valid(dest, sha, 5)
    download_one(Task(url, dest, sha, 5))
    assert dest.read_bytes() == b"hello"


def test_download_all_progress_and_dedupe(tmp_path):
    tasks = []
    for i in range(10):
        url, sha = make_src(tmp_path, f"{i}.bin", bytes([i]) * 10)
        tasks.append(Task(url, tmp_path / "out" / f"{i}.bin", sha, 10))
    tasks.append(tasks[0])  # duplicate destination
    seen = []
    assert download_all(tasks, lambda d, t: seen.append((d, t))) == 10
    assert seen[-1] == (10, 10)
    assert download_all(tasks) == 0  # everything cached


def test_cancel(tmp_path):
    url, sha = make_src(tmp_path, "a.bin", b"x")
    ev = threading.Event()
    ev.set()
    with pytest.raises(Cancelled):
        download_all([Task(url, tmp_path / "o.bin", sha, 1)], cancel=ev)
