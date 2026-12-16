"""Persistent raster tiles shared by the interactive and report renderers.

SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import ast
import fcntl
from functools import wraps
import hashlib
import io
import json
import math
import os
import re
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit


GIB = 1024 ** 3
DAY = 86400
PREFERENCES_PATH = Path.home() / "Library/Application Support/myCamino/tile-cache.json"
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tile-cache-maintenance")
_GUARD = threading.Lock()
_LOCKS = tuple(threading.Lock() for _ in range(64))
_SCHEDULED = {}
_SCHEDULE_LOCK = threading.Lock()


@dataclass(frozen=True)
class CachePreferences:
    limit_gib: float = 5.0
    expire_days: float = 0.0

    def __post_init__(self):
        if not all(math.isfinite(value) and value >= 0 for value in (self.limit_gib, self.expire_days)):
            raise ValueError("Cache limits must be finite, non-negative numbers.")


def load_preferences(path=None):
    try:
        data = json.loads(Path(path or PREFERENCES_PATH).read_text(encoding="utf-8"))
        return CachePreferences(float(data["limit_gib"]), float(data["expire_days"]))
    except (OSError, ValueError, TypeError, KeyError):
        return CachePreferences()


def save_preferences(preferences, path=None):
    from json_storage import atomic_write_json

    atomic_write_json(path or PREFERENCES_PATH, {
        "limit_gib": preferences.limit_gib, "expire_days": preferences.expire_days,
    })


def tile_key(url, headers=None):
    # Keep custom URLs, credentials and content-negotiating request headers distinct.
    # None of that information is stored as plaintext in a new tile entry.
    header_pairs = sorted((key.lower(), str(value)) for key, value in (headers or {}).items())
    return hashlib.sha256(json.dumps((url, header_pairs)).encode("utf-8")).hexdigest()


def _public_osm(url):
    return urlsplit(url).hostname == "tile.openstreetmap.org"


def _http_date(value):
    try:
        return parsedate_to_datetime(value).timestamp()
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None


def _freshness(headers, fetched, osm):
    directives = dict(item.strip().lower().partition("=")[::2]
                      for item in headers.get("cache-control", "").split(",") if item.strip())
    try:
        max_age = max(0, int(directives["max-age"].strip('"')))
    except (ValueError, KeyError):
        max_age = None
    try:
        age = max(0, int(headers.get("age", 0)))
    except ValueError:
        age = 0
    expires = _http_date(headers.get("expires"))
    date = _http_date(headers.get("date"))
    if "no-cache" in directives or headers.get("vary", "").strip() == "*":
        fresh_until = fetched
    elif max_age is not None:
        fresh_until = fetched + max_age - max(age, fetched - date if date else 0)
    else:
        fresh_until = expires if expires is not None else (fetched + 7 * DAY if osm else None)
    return fresh_until, "no-store" not in directives and headers.get("vary", "").strip() != "*"


def _allows_stale_on_error(metadata, now):
    headers = metadata.get("headers") or {}
    directives = dict(item.strip().lower().partition("=")[::2]
                      for item in headers.get("cache-control", "").split(",") if item.strip())
    if directives.keys() & {"must-revalidate", "no-cache", "no-store"}:
        return False
    try:
        return now <= metadata["fresh_until"] + max(0, int(directives["stale-if-error"].strip('"')))
    except (ValueError, KeyError, TypeError):
        return False


def _read_legacy_array(path):
    """Read only the NumPy raster representation produced by Contextily."""
    import pickle
    import numpy as np
    from joblib.numpy_pickle import NumpyArrayWrapper, NumpyUnpickler

    class RasterUnpickler(NumpyUnpickler):
        def find_class(self, module, name):
            if (module, name) == ("joblib.numpy_pickle", "NumpyArrayWrapper"):
                return NumpyArrayWrapper
            if module == "numpy" and name in {"ndarray", "dtype"}:
                return getattr(np, name)
            raise pickle.UnpicklingError("Not a legacy raster")

        def load_build(self):
            obj = self.stack[-2]
            if not isinstance(obj, (NumpyArrayWrapper, np.dtype)):
                raise pickle.UnpicklingError("Unexpected legacy raster state")
            pickle._Unpickler.load_build(self)
            if isinstance(obj, NumpyArrayWrapper):
                if (obj.dtype != np.uint8 or obj.subclass is not np.ndarray
                        or obj.order not in {"C", "F"} or len(obj.shape) != 3
                        or obj.shape[2] not in {3, 4}
                        or any(not isinstance(size, int) or not 1 <= size <= 4096 for size in obj.shape)
                        or math.prod(obj.shape) > 32 * 1024 ** 2):
                    raise pickle.UnpicklingError("Invalid legacy raster dimensions")
                self.stack[-1] = obj.read(self, self.ensure_native_byte_order)

        dispatch = NumpyUnpickler.dispatch.copy()
        dispatch[pickle.BUILD[0]] = load_build
        for opcode in (pickle.EXT1, pickle.EXT2, pickle.EXT4):
            dispatch.pop(opcode[0], None)

    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > 32 * 1024 ** 2 + 4096:
            raise ValueError("Oversized legacy raster")
        return RasterUnpickler("", stream, True).load()


@contextmanager
def cache_in_use(root):
    """Keep cleanup out for the whole rendering job, including across launches."""
    root = Path(root)
    try:
        root.mkdir(parents=True, exist_ok=True)
        handle = (root / ".mycamino-cache.lock").open("a+b")
    except OSError:
        yield False
        return
    with handle:
        fcntl.flock(handle, fcntl.LOCK_SH)
        yield True


def cache_job(root_for_job):
    """Keep automatic and explicit cleanup outside a multi-map operation."""
    def decorate(function):
        @wraps(function)
        def run(*args, **kwargs):
            root = root_for_job()
            try:
                with cache_in_use(root):
                    return function(*args, **kwargs)
            finally:
                schedule_maintenance(root)
        return run
    return decorate


@dataclass(frozen=True)
class _Candidate:
    path: Path
    bytes: int
    used: float
    fetched: float
    protected_until: float
    legacy: bool = False


@dataclass(frozen=True)
class CacheUsage:
    bytes: int
    removable_bytes: int


class TileCache:
    def __init__(self, root):
        self.root = Path(root)
        self.directory = self.root / "raster-v1"
        self.legacy = self.root / "contextily/tile/_fetch_tile"
        self._legacy_entries = None
        self._legacy_stamp = None
        self._legacy_lock = threading.Lock()

    def _path(self, key):
        return self.directory / key[:2] / (key + ".tile")

    @staticmethod
    def _decode(payload):
        import numpy as np
        from PIL import Image

        with Image.open(io.BytesIO(payload)) as image:
            if max(image.size) > 4096:
                raise ValueError("Oversized tile")
            return np.asarray(image.convert("RGBA"))

    @staticmethod
    def _read(path, *, body=True):
        with path.open("rb") as stream:
            metadata = json.loads(stream.readline(16384))
            if not isinstance(metadata, dict):
                raise ValueError("Invalid tile metadata")
            payload = stream.read(32 * 1024 ** 2 + 1) if body else None
            if body and (not payload or len(payload) > 32 * 1024 ** 2):
                raise ValueError("Invalid cached tile size")
            return metadata, payload

    @staticmethod
    def _write(path, metadata, payload):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(json.dumps(metadata, separators=(",", ":")).encode("utf-8") + b"\n")
                stream.write(payload)
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _legacy_index(self):
        with self._legacy_lock:
            try:
                stamp = self.legacy.stat().st_mtime_ns
            except OSError:
                return {}
            if self._legacy_entries is not None and stamp == self._legacy_stamp:
                return self._legacy_entries
            entries = {}
            for candidate, key in self._legacy_candidates():
                if key is not None and (key not in entries or candidate.fetched > entries[key].fetched):
                    entries[key] = candidate
            self._legacy_entries, self._legacy_stamp = entries, stamp
            return entries

    def _legacy_candidates(self):
        for folder in self.legacy.glob("*"):
            if folder.is_symlink() or not re.fullmatch(r"[a-f0-9]{32}", folder.name):
                continue
            try:
                metadata = folder / "metadata.json"
                output = folder / "output.pkl"
                if metadata.is_symlink() or output.is_symlink():
                    continue
                args = json.loads(metadata.read_text(encoding="utf-8"))["input_args"]
                url = ast.literal_eval(args["tile_url"])
                headers = ast.literal_eval(args.get("headers", "{}"))
                if not isinstance(url, str) or not isinstance(headers, dict):
                    continue
                stat = output.stat()
                if stat.st_uid != os.getuid() or stat.st_mode & 0o022:
                    continue
                fetched = stat.st_mtime
                candidate = _Candidate(folder, stat.st_size + metadata.stat().st_size,
                                       metadata.stat().st_mtime, fetched,
                                       fetched + 7 * DAY if _public_osm(url) else 0., True)
                yield candidate, tile_key(url, headers)
            except (OSError, ValueError, KeyError, TypeError, SyntaxError):
                continue

    def _import_legacy(self, key, now, osm):
        candidate = self._legacy_index().get(key)
        if candidate is None or (osm and candidate.protected_until <= now):
            return None
        import numpy as np
        from PIL import Image

        # Only read matching files from our existing user-owned Contextily cache.
        try:
            array = _read_legacy_array(candidate.path / "output.pkl")
            if (not isinstance(array, np.ndarray) or array.dtype != np.uint8
                    or array.ndim != 3 or array.shape[2] not in (3, 4)
                    or not 0 < min(array.shape[:2]) <= max(array.shape[:2]) <= 4096):
                return None
            image = io.BytesIO()
            Image.fromarray(array).save(image, format="PNG")
            payload = image.getvalue()
            metadata = self._metadata({}, candidate.fetched, osm)
            return metadata, payload, self._decode(payload)
        except Exception:
            return None  # Corrupt or incompatible legacy cache is an ordinary miss.

    @staticmethod
    def _metadata(headers, fetched, osm):
        fresh_until, cacheable = _freshness(headers, fetched, osm)
        return {"headers": headers, "fetched": fetched, "fresh_until": fresh_until,
                "protected_until": (fresh_until or fetched) if osm else 0., "cacheable": cacheable}

    def is_fresh(self, url, headers=None, *, now=None):
        now = time.time() if now is None else now
        key = tile_key(url, headers)
        try:
            path = self._path(key)
            metadata, _ = self._read(path, body=False)
            until = metadata["fresh_until"]
            return (until is None or until > now) and path.stat().st_size > 64
        except (OSError, ValueError, KeyError, TypeError):
            legacy = self._legacy_index().get(key)
            return bool(legacy and (not _public_osm(url) or legacy.protected_until > now))

    def read_fresh_raster(self, url, headers=None):
        """Fast, read-only path for painting; never wait for cleanup or an HTTP fetch."""
        from PIL import Image

        path = self._path(tile_key(url, headers))
        now = time.time()
        try:
            metadata, payload = self._read(path)
            until = metadata["fresh_until"]
            if not metadata.get("cacheable") or (until is not None and until <= now):
                return None
            with Image.open(io.BytesIO(payload)) as image:
                if max(image.size) > 4096:
                    return None
                image.verify()
        except (OSError, ValueError, KeyError, TypeError, SyntaxError, Image.DecompressionBombError):
            # Atomic replacements are safe to read without a lease. An eviction
            # can race the lookup and is treated as an ordinary cache miss.
            return None
        try:
            if now - path.stat().st_mtime >= 60:
                os.utime(path, None)
        except OSError:
            pass
        return payload, until

    def fetch(self, url, headers, request, *, event=None, with_freshness=False, use_stale_on_error=False,
              with_cacheability=False, force_revalidate=False):
        """Return decoded pixels. A failed transfer never becomes a cache entry."""
        key = tile_key(url, headers)
        osm = _public_osm(url)
        path = self._path(key)
        notify = event or (lambda _kind: None)
        metadata, payload = {}, None

        def result(array):
            if with_cacheability:
                return array, metadata.get("cacheable", False)
            if not with_freshness:
                return array
            return array, metadata["fresh_until"] if metadata.get("cacheable") else metadata["fetched"]

        with cache_in_use(self.root) as writable, _LOCKS[int(key[:2], 16) % len(_LOCKS)]:
            now = time.time()
            if writable:
                try:
                    metadata, payload = self._read(path)
                    until = metadata["fresh_until"]
                    array = self._decode(payload)
                    if not force_revalidate and (until is None or until > now):
                        try:
                            if now - path.stat().st_mtime >= 60:
                                os.utime(path, None)
                        except OSError:
                            pass
                        notify("cached")
                        return result(array)
                except (OSError, ValueError, KeyError, TypeError, SyntaxError):
                    metadata, payload = {}, None
                if payload is None and (imported := self._import_legacy(key, now, osm)) is not None:
                    metadata, payload, array = imported
                    try:
                        self._write(path, metadata, payload)
                    except OSError:
                        pass
                    candidate = self._legacy_index().get(key)
                    if candidate is not None:
                        try:
                            os.utime(candidate.path / "metadata.json", None)
                        except OSError:
                            pass
                    if not force_revalidate:
                        notify("cached")
                        return result(array)
            conditional = dict(headers or {})
            saved_headers = metadata.get("headers") or {}
            if not isinstance(saved_headers, dict):
                saved_headers = {}
            for source, target in (("etag", "If-None-Match"), ("last-modified", "If-Modified-Since")):
                if saved_headers.get(source):
                    conditional[target] = saved_headers[source]
            if use_stale_on_error:
                from map_provider_utils import TileCacheMissError, TileTransferPaused
                from network_availability import network_availability

                fallback = payload is not None and _allows_stale_on_error(metadata, now)
                if fallback and (use_stale_on_error == "offline" or network_availability.offline):
                    notify("stale")
                    return result(array)
                try:
                    response = request(url, headers=conditional)
                except TileCacheMissError as exc:
                    detail = ("A cached tile requires online revalidation." if payload is not None
                              else "A required tile is missing from the cache.")
                    raise TileCacheMissError(detail + " " + str(exc)) from None
                except TileTransferPaused:
                    if not fallback:
                        raise
                    notify("stale")
                    return result(array)
            else:
                response = request(url, headers=conditional)
            try:
                status = response.status_code
                if status >= 400:
                    # Preserve HTTP status for the renderer's 404 fallback without leaking the URL.
                    import requests
                    raise requests.HTTPError(f"Tile provider returned HTTP {status}.", response=response)
                fields = {"cache-control", "expires", "etag", "last-modified", "date", "age", "vary"}
                received = {key.lower(): str(value) for key, value in response.headers.items()
                            if key.lower() in fields}
                if status == 304 and payload is not None:
                    received = {**{k: v for k, v in saved_headers.items() if k not in {"age", "date"}}, **received}
                    event_kind = "revalidated"
                elif status == 200:
                    payload = response.content
                    event_kind = "downloaded"
                else:
                    raise ValueError(f"Unexpected tile response (HTTP {status}).")
                if len(payload) > 32 * 1024 ** 2:
                    raise ValueError("Oversized tile")
                try:
                    array = self._decode(payload)
                except (OSError, ValueError, SyntaxError) as exc:
                    raise ValueError("Map provider returned an invalid tile image.") from exc
                metadata = self._metadata(received, time.time(), osm)
                if writable:
                    try:
                        if metadata["cacheable"]:
                            self._write(path, metadata, payload)
                        else:
                            path.unlink(missing_ok=True)
                    except OSError:
                        pass
                notify(event_kind)
                return result(array)
            finally:
                close = getattr(response, "close", None)
                if callable(close) and (getattr(response, "raw", None) is not None or not hasattr(response, "raw")):
                    close()

    def candidates(self):
        raster_paths = () if self.directory.is_symlink() else self.directory.glob("*/*.tile")
        for path in raster_paths:
            if (path.parent.is_symlink() or path.is_symlink()
                    or not re.fullmatch(r"[a-f0-9]{64}\.tile", path.name)
                    or path.parent.name != path.name[:2]):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            try:
                metadata, _ = self._read(path, body=False)
                fetched, protected = float(metadata["fetched"]), float(metadata["protected_until"])
            except (ValueError, OSError, TypeError, KeyError):
                fetched, protected = stat.st_mtime, stat.st_mtime + 7 * DAY
            yield _Candidate(path, stat.st_size, stat.st_mtime, fetched, protected)
        for candidate, _ in self._legacy_candidates():
            yield candidate

    def usage(self):
        now, total, removable = time.time(), 0, 0
        for candidate in self.candidates():
            total += candidate.bytes
            if candidate.protected_until <= now:
                removable += candidate.bytes
        return CacheUsage(total, removable)

    def cleanup(self, preferences=None, *, clear=False, now=None):
        """Remove eligible entries, or return None if a renderer holds a lease."""
        now = time.time() if now is None else now
        preferences = preferences or load_preferences()
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / ".mycamino-cache.lock").open("a+b") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return None
            entries = list(self.candidates())
            total, removed = sum(item.bytes for item in entries), 0
            if not (clear or preferences.expire_days or (preferences.limit_gib and total > preferences.limit_gib * GIB)):
                return 0
            for item in sorted(entries, key=lambda row: row.used):
                if item.protected_until > now:
                    continue
                expired = preferences.expire_days and item.fetched < now - preferences.expire_days * DAY
                over = preferences.limit_gib and total > preferences.limit_gib * GIB
                if not (clear or expired or over):
                    continue
                try:
                    if item.legacy:
                        shutil.rmtree(item.path)
                    else:
                        item.path.unlink()
                except OSError:
                    continue
                total -= item.bytes
                removed += item.bytes
            return removed


_CACHES = {}


def cache_for(root):
    root = Path(root).expanduser().resolve()
    with _GUARD:
        if root not in _CACHES:
            _CACHES[root] = TileCache(root)
        return _CACHES[root]


def schedule_maintenance(root, *, force=False, delay_seconds=0.0):
    """Coalesce cleanup requests and retry the lease without scanning a busy cache."""
    cache = cache_for(root)
    with _SCHEDULE_LOCK:
        previous, inflight, pending = _SCHEDULED.get(cache.root, (float("-inf"), False, False))
        if inflight:
            _SCHEDULED[cache.root] = (previous, True, pending or force)
            return
        if not force and time.monotonic() - previous < 60:
            return
        _SCHEDULED[cache.root] = (previous, True, False)

    def submit():
        try:
            _EXECUTOR.submit(run)
        except RuntimeError:
            pass  # The application is shutting down.

    def run():
        busy = False
        try:
            busy = cache.cleanup() is None
        except OSError:
            pass
        finally:
            with _SCHEDULE_LOCK:
                _, _, pending = _SCHEDULED[cache.root]
                _SCHEDULED[cache.root] = (time.monotonic(), busy or pending, False)
            if busy:
                retry = threading.Timer(5., submit)
                retry.daemon = True
                retry.start()
            elif pending:
                submit()

    if delay_seconds and not force:
        delayed = threading.Timer(delay_seconds, submit)
        delayed.daemon = True
        delayed.start()
    else:
        submit()


def inspect_cache(root, *, clear=False):
    """Run disk-intensive UI actions off the AppKit thread."""
    cache = cache_for(root)
    return _EXECUTOR.submit(cache.cleanup, clear=True) if clear else _EXECUTOR.submit(cache.usage)
