"""Disposable, local cache of validated report photo dimensions and print JPEGs."""

# SPDX-License-Identifier: GPL-3.0-or-later

import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile, mkdtemp
import time
from weakref import finalize

CACHE_VERSION = 1
DEFAULT_CACHE_DIRECTORY = Path.home() / "Library" / "Caches" / "myCamino" / "report-photos"
MAX_BYTES = 2 * 1024 ** 3
MAX_ENTRIES = 50_000


def _key(*values):
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


class ReportPhotoCache:
    def __init__(self, directory=None):
        self.directory = Path(directory or DEFAULT_CACHE_DIRECTORY) / f"v{CACHE_VERSION}"

    def _entry(self, path, signature):
        key = _key(str(path), signature)
        return self.directory / key[:2] / key

    def dimensions(self, path, signature):
        record = self._entry(path, signature) / "dimensions.json"
        try:
            size = tuple(json.loads(record.read_text(encoding="utf-8")))
            if len(size) == 2 and all(type(value) is int and value > 0 for value in size):
                # Recency affects eviction only, not whether a check is valid.
                try:
                    if time.time() - record.stat().st_mtime > 3600:
                        os.utime(record, None)
                except OSError:
                    pass
                return size
        except (OSError, ValueError, TypeError):
            pass
        return None

    def pin(self, photo, size, quality, target):
        directory = self._entry(photo.path, photo.signature)
        path = directory / f"{size}-{quality}.jpeg"
        try:
            try:
                os.link(path, target)
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                shutil.copyfile(path, target)
            if not _is_complete_jpeg(target):
                target.unlink(missing_ok=True)
                path.unlink(missing_ok=True)
                return False
            try:
                if time.time() - path.stat().st_mtime > 3600:
                    os.utime(path, None)
            except OSError:
                pass  # The job already owns its copy or hard link.
            return True
        except OSError:
            target.unlink(missing_ok=True)
            return False

    def remember(self, photo, dimensions, size, quality, target):
        directory = self._entry(photo.path, photo.signature)
        try:
            directory.mkdir(parents=True, exist_ok=True)
            try:
                os.link(target, directory / f"{size}-{quality}.jpeg")
            except FileExistsError:
                pass
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                _install_bytes(directory / f"{size}-{quality}.jpeg", target.read_bytes())
            if not (directory / "dimensions.json").is_file() or self.dimensions(photo.path, photo.signature) is None:
                _install_bytes(directory / "dimensions.json", json.dumps(dimensions).encode())
        except OSError:
            pass  # The job already has its print image; persistence is optional.

    def prune(self):
        try:
            entries = []
            for path in self.directory.glob("*/*/*"):
                try:
                    if path.suffix not in {".jpeg", ".json"}:
                        continue
                    stat = path.stat()
                    entries.append((path.suffix == ".json", stat.st_mtime_ns, stat.st_size, path))
                except OSError:
                    continue
            total = sum(size for _, _, size, _ in entries)
            count = len(entries)
            if total <= MAX_BYTES and count <= MAX_ENTRIES:
                return
            # Keep compact validation records even when old print rasters are evicted.
            for _, _, size, path in sorted(entries):
                if total <= MAX_BYTES and count <= MAX_ENTRIES:
                    break
                try:
                    path.unlink()
                    total -= size
                    count -= 1
                except OSError:
                    pass
                try:
                    path.parent.rmdir()
                except OSError:
                    pass
        except OSError:
            pass


def _is_complete_jpeg(path):
    with path.open("rb") as handle:
        if handle.read(2) != b"\xff\xd8":
            return False
        handle.seek(-2, os.SEEK_END)
        return handle.read(2) == b"\xff\xd9"


def _install_bytes(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


class PreparedPhotoSpool:
    """Keep the job's immutable print images alive through report writing and retries."""

    def __init__(self, cache):
        try:
            cache.directory.mkdir(parents=True, exist_ok=True)
            self.scratch = Path(mkdtemp(prefix="report-photo-job-", dir=cache.directory))
        except OSError:
            self.scratch = Path(mkdtemp(prefix="report-photo-job-"))
        finalize(self, shutil.rmtree, self.scratch, ignore_errors=True)
        self.count = 0

    def target(self):
        self.count += 1
        return self.scratch / f"{self.count}.jpeg"
