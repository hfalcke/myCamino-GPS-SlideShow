"""Small compatibility helpers for resilient Contextily basemap downloads."""

from __future__ import annotations

from contextlib import contextmanager
from collections import OrderedDict
from dataclasses import dataclass, field
from threading import RLock

import numpy as np


_TILE_FETCH_LOCK = RLock()


class TileRenderBatch:
    """Share pixels between overlapping pages in one bounded report batch."""
    def __init__(self, *, pages=8, byte_limit=64 * 1024**2):
        self.pages, self.byte_limit = pages, byte_limit
        self.tiles = OrderedDict()
        self.bytes = self.count = 0

    def finish_page(self):
        self.count += 1
        if self.count >= self.pages:
            self.tiles.clear()
            self.bytes = self.count = 0

    def get(self, key):
        if key in self.tiles:
            self.tiles.move_to_end(key)
            return self.tiles[key]
        return None

    def put(self, key, pixels):
        if pixels.nbytes > self.byte_limit:
            return
        while self.bytes + pixels.nbytes > self.byte_limit:
            self.bytes -= self.tiles.popitem(last=False)[1].nbytes
        self.tiles[key] = pixels
        self.bytes += pixels.nbytes


@dataclass
class MissingTileReport:
    """Tiles that were unavailable but did not prevent map rendering."""

    urls: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.urls)

    def status_text(self) -> str:
        if self.count == 1:
            return "1 unavailable map tile skipped."
        return f"{self.count} unavailable map tiles skipped."


def _is_http_404(exc: Exception, requests_module) -> bool:
    """Recognize Contextily's 404 exception across its supported versions."""
    http_error = getattr(requests_module, "HTTPError", ())
    if not isinstance(exc, http_error):
        return False
    response = getattr(exc, "response", None)
    if getattr(response, "status_code", None) == 404:
        return True
    # Contextily 1.7 raises a replacement HTTPError without attaching response.
    return "404" in str(exc)


@contextmanager
def tolerate_missing_tiles(contextily_module, *, cache_dir=None, event=None, use_stale_on_error=False,
                           render_batch=None, on_unstorable=None, force_revalidate=False):
    """Let a Contextily render continue when individual tiles return HTTP 404.

    Successful tiles use the shared cache when provided. The blank fallback is not
    cached, so a temporarily unavailable tile can be fetched during a later run.
    """
    tile_module = getattr(contextily_module, "tile", None)
    original_fetch = getattr(tile_module, "_fetch_tile", None)
    memory = getattr(tile_module, "memory", None)
    original_cache = getattr(memory, "cache", None)
    requests_module = getattr(tile_module, "requests", None)
    report = MissingTileReport()

    if not callable(original_fetch) or not callable(original_cache) or requests_module is None:
        yield report
        return

    with _TILE_FETCH_LOCK:
        if cache_dir is None:
            cached_original_fetch = original_cache(original_fetch)
        else:
            from map_tile_cache import cache_for, tile_key
            cache = cache_for(cache_dir)

            def cached_original_fetch(tile_url, _wait, _max_retries, headers):
                if render_batch is not None:
                    key = tile_key(tile_url, headers)
                    if (pixels := render_batch.get(key)) is not None:
                        if event is not None:
                            event("shared")
                        return pixels
                    pixels, cacheable = cache.fetch(tile_url, headers, requests_module.get, event=event,
                                                    use_stale_on_error=use_stale_on_error, with_cacheability=True,
                                                    force_revalidate=force_revalidate)
                    if cacheable:
                        render_batch.put(key, pixels)
                    elif on_unstorable is not None:
                        on_unstorable()
                    return pixels
                return cache.fetch(tile_url, headers, requests_module.get, event=event,
                                   use_stale_on_error=use_stale_on_error)

        def fetch_with_missing_tile_fallback(tile_url, wait, max_retries, headers):
            try:
                return cached_original_fetch(tile_url, wait, max_retries, headers)
            except Exception as exc:
                if not _is_http_404(exc, requests_module):
                    raise
                report.urls.append(str(tile_url))
                if event is not None:
                    event("unavailable")
                return np.zeros((256, 256, 4), dtype=np.uint8)

        def cache_with_uncached_fallback(function, *args, **kwargs):
            if function is fetch_with_missing_tile_fallback:
                return fetch_with_missing_tile_fallback
            return original_cache(function, *args, **kwargs)

        tile_module._fetch_tile = fetch_with_missing_tile_fallback
        memory.cache = cache_with_uncached_fallback
        try:
            yield report
        finally:
            memory.cache = original_cache
            tile_module._fetch_tile = original_fetch
