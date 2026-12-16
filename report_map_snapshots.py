"""Project-owned, attributed basemap images. No route or report text is stored."""

# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import math
import os
import tempfile


_BOUNDS = ("min_x", "max_x", "min_y", "max_y")
_METADATA = "myCamino map snapshot"


def _extent(extent):
    return tuple(round(float(extent[key]), 2) for key in _BOUNDS)


class ReportMapSnapshots:
    def __init__(self, directory):
        self.directory = Path(directory)

    @staticmethod
    def _identity(provider, extent, fingerprints):
        return {"version": 1, "provider": "geoapify", "style": provider,
                "extent": list(_extent(extent)), "geometry": list(fingerprints)}

    def _prefix(self, identity):
        return sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()

    def load(self, provider, extent, fingerprints, pixels, zoom):
        from PIL import Image
        import numpy as np

        identity = self._identity(provider, extent, fingerprints)
        best = None
        for path in sorted(self.directory.glob(self._prefix(identity) + "-*.png")):
            try:
                with Image.open(path) as image:
                    data = json.loads(image.info[_METADATA])
                    if (any(data[key] != value for key, value in identity.items()) or not data["attribution"]
                            or data["zoom"] < zoom or len(data["requested_pixels"]) != 2
                            or any(old < new for old, new in zip(data["requested_pixels"], pixels))
                            or list(image.size) != data["raster_pixels"]):
                        continue
                    captured = data["captured_at"]
                    if not isinstance(captured, str) or not isinstance(data["attribution"], str):
                        continue
                    candidate = (bool(data.get("refreshed")), captured)
                    if (best is None or candidate[0] > best[3] or (candidate[0] == best[3]
                            and (candidate[1] > best[2] if candidate[0] else candidate[1] < best[2]))):
                        best = np.asarray(image.convert("RGB")).copy(), data["attribution"], candidate[1], candidate[0]
            except (OSError, ValueError, TypeError, KeyError, IndexError, Image.DecompressionBombError):
                continue
        return best

    def save(self, provider, extent, fingerprints, pixels, zoom, raster, raster_extent, attribution, *,
             staging=None, captured_at=None):
        from PIL import Image, PngImagePlugin
        import numpy as np

        if not attribution or not fingerprints or not all(fingerprints):
            return
        left, right, bottom, top = map(float, raster_extent)
        x0, x1, y0, y1 = map(extent.__getitem__, _BOUNDS)
        if not (left <= x0 < x1 <= right and bottom <= y0 < y1 <= top):
            return
        image = Image.fromarray(np.asarray(raster)).convert("RGB")
        x_scale, y_scale = image.width / (right - left), image.height / (top - bottom)
        box = ((x0 - left) * x_scale, (top - y1) * y_scale,
               (x1 - left) * x_scale, (top - y0) * y_scale)
        size = (max(1, math.floor(box[2] - box[0])), max(1, math.floor(box[3] - box[1])))
        image = image.resize(size, Image.Resampling.BILINEAR, box=box)
        identity = self._identity(provider, extent, fingerprints)
        # A higher-detail request must not overwrite an earlier eligible view.
        name = f"{self._prefix(identity)}-{zoom:02d}-{pixels[0]}x{pixels[1]}.png"
        data = {**identity, "attribution": attribution, "zoom": zoom, "requested_pixels": list(pixels),
                "raster_pixels": list(image.size), "captured_at": captured_at or datetime.now(timezone.utc).isoformat(),
                "refreshed": staging is not None}
        info = PngImagePlugin.PngInfo()
        info.add_text(_METADATA, json.dumps(data, separators=(",", ":")))
        directory = Path(staging) if staging is not None else self.directory
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / name
        with tempfile.NamedTemporaryFile(dir=directory, suffix=".png", delete=False) as stream:
            temporary = Path(stream.name)
        try:
            image.save(temporary, pnginfo=info)
            if staging is not None:
                os.replace(temporary, target)
            else:
                # First complete image wins, including simultaneous exports.
                try:
                    os.link(temporary, target)
                except FileExistsError:
                    # Repair a corrupt local image without replacing a readable snapshot.
                    try:
                        with Image.open(target) as existing:
                            json.loads(existing.info[_METADATA])
                            existing.verify()
                    except (OSError, ValueError, KeyError, Image.DecompressionBombError):
                        os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return True

    def install_refresh(self, staging):
        self.directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".previous-", dir=staging) as previous:
            installed = []
            try:
                for path in sorted(Path(staging).glob("*.png")):
                    target = self.directory / path.name
                    backup = Path(previous) / path.name
                    if target.exists():
                        os.link(target, backup)
                    os.replace(path, target)
                    installed.append((target, backup))
            except OSError:
                for target, backup in reversed(installed):
                    if backup.exists():
                        os.replace(backup, target)
                    else:
                        target.unlink(missing_ok=True)
                raise
