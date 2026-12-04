from __future__ import annotations

from collections import OrderedDict
import hashlib
import time
from pathlib import Path

from PySide6.QtCore import QObject, QSize, QThreadPool, Qt, Signal, QSaveFile, QIODevice
from PySide6.QtGui import QGuiApplication, QImage, QImageReader, QPixmap

from ..services.remote_assets import ensure_cache_path, ui_asset_warmup_plan
from .workers import run_worker


class PortraitLoader(QObject):
    """Shared asynchronous portrait decoder and GUI-thread pixmap cache.

    Roster delegates request portraits only when a card is actually painted.
    QImage decoding stays on a small private thread pool while QPixmap creation
    remains on the GUI thread and is shared across every page/dialog.  This keeps
    cold-cache scrolling light and avoids storing duplicate scaled pixmaps in
    each roster model.
    """

    imageReady = Signal(str, object)
    imageFailed = Signal(str)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        max_items: int = 1800,
        max_pixmaps: int = 512,
        decode_edge: int = 768,
    ):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.max_items = max(24, int(max_items))
        self.max_pixmaps = max(64, int(max_pixmaps))
        self.decode_edge = max(256, int(decode_edge))
        self._cache_bytes = 0
        self._max_cache_bytes = 512 * 1024 * 1024
        self._cache_revisions = {}
        self._thumbnail_dir = None
        self._cache: OrderedDict[str, QImage] = OrderedDict()
        self._pixmaps: OrderedDict[tuple[str, int, int, int], QPixmap] = OrderedDict()
        self._pending: set[str] = set()
        self._requests_suspended = False
        self._failed: OrderedDict[str, tuple[int, int]] = OrderedDict()

    @staticmethod
    def _file_revision(key: str) -> tuple[int, int]:
        try:
            stat = Path(key).stat()
            return int(stat.st_mtime_ns), int(stat.st_size)
        except OSError:
            return 0, 0

    def get(self, path: str | Path | None) -> QImage | None:
        if not path:
            return None
        key = str(path)
        image = self._cache.get(key)
        if image is not None:
            self._cache.move_to_end(key)
            return image
        # Local cache misses must not show a placeholder and repaint later.
        # Decode on the GUI thread only from disk (never perform network I/O).
        if self._requests_suspended:
            return None
        revision = self._file_revision(key)
        if revision[1] == 0 or self._failed.get(key) == revision:
            return None
        try:
            _, actual, image = self._decode(key, revision, allow_download=False)
        except (OSError, ValueError, RuntimeError):
            image = None
            actual = revision
        if self._file_revision(key) != actual:
            return None
        if image is None or image.isNull():
            self._remember_failure(key, actual)
            return None
        self._store_image(key, actual, image)
        return image

    def pixmap(self, path: str | Path | None, size: QSize, *, dpr: float | None = None) -> QPixmap | None:
        """Return a shared scaled pixmap, or queue a decode and return ``None``."""
        if not path:
            return None
        key = str(path)
        width, height = max(1, int(size.width())), max(1, int(size.height()))
        if dpr is None:
            screen = QGuiApplication.primaryScreen()
            dpr = float(screen.devicePixelRatio()) if screen is not None else 1.0
        dpr = max(1.0, float(dpr))
        physical_width = max(1, int(round(width * dpr)))
        physical_height = max(1, int(round(height * dpr)))
        # Physical dimensions alone are not a safe cache key: e.g. 100 logical
        # px at 150% DPI and 150 logical px at 100% DPI both decode to 150px,
        # but the QPixmap device-pixel ratio must differ. Reusing the former on
        # the latter makes Qt rescale it again and visibly softens portraits.
        dpr_key = max(100, int(round(dpr * 100)))
        cache_key = (key, physical_width, physical_height, dpr_key)
        pix = self._pixmaps.get(cache_key)
        if pix is not None:
            self._pixmaps.move_to_end(cache_key)
            return pix
        image = self.get(key)
        if image is None:
            self.request(key)
            return None
        pix = QPixmap.fromImage(image).scaled(
            physical_width,
            physical_height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pix.setDevicePixelRatio(dpr)
        self._pixmaps[cache_key] = pix
        self._pixmaps.move_to_end(cache_key)
        while len(self._pixmaps) > self.max_pixmaps:
            self._pixmaps.popitem(last=False)
        return pix

    def settled(self, path: str | Path) -> bool:
        key = str(path)
        return key in self._cache or self._failed.get(key) == self._file_revision(key)

    def reserve(self, count: int) -> None:
        # A complete picker batch must fit in the cache at once.
        self.max_items = max(self.max_items, int(count) + 24)

    def suspend_requests(self) -> None:
        self._requests_suspended = True

    def resume_requests(self) -> None:
        self._requests_suspended = False

    def _edge_for(self, key):
        parts = Path(key).parts
        if 'assets' in parts:
            category = parts[parts.index('assets') + 1] if parts.index('assets') + 1 < len(parts) else ''
            if category == 'icons':
                return min(self.decode_edge, 192)
            if category == 'weapons':
                return min(self.decode_edge, 320)
        return self.decode_edge

    def _thumbnail_path(self, key, revision):
        if self._thumbnail_dir is None or revision == (0, 0):
            return None
        # Only static API assets; extracted/local custom art is not duplicated.
        parts = Path(key).parts
        if 'remote-api-cache' not in parts or 'assets' not in parts:
            return None
        category = parts[parts.index('assets') + 1] if parts.index('assets') + 1 < len(parts) else ''
        if category not in {'icons', 'portraits', 'weapons', 'gacha'}:
            return None
        digest = hashlib.sha256(repr((key, revision, self._edge_for(key))).encode('utf-8')).hexdigest()
        return self._thumbnail_dir / (digest + '.png')

    def _decode(self, key, revision, *, allow_download=True):
        if revision[1] == 0 and allow_download and ensure_cache_path(key):
            revision = self._file_revision(key)
        thumbnail = self._thumbnail_path(key, revision)
        if thumbnail is not None and thumbnail.is_file():
            image = QImage(str(thumbnail))
            if not image.isNull() and max(image.width(), image.height()) <= self._edge_for(key):
                return key, revision, image
        reader = QImageReader(key)
        reader.setAutoTransform(True)
        source_size = reader.size()
        edge = self._edge_for(key)
        scaled = source_size.isValid() and max(source_size.width(), source_size.height()) > edge
        if scaled:
            reader.setScaledSize(source_size.scaled(QSize(edge, edge), Qt.AspectRatioMode.KeepAspectRatio))
        image = reader.read()
        if not image.isNull() and max(image.width(), image.height()) > edge:
            image = image.scaled(edge, edge, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            scaled = True
        if scaled and thumbnail is not None and not image.isNull() and self._file_revision(key) == revision:
            # A generated thumbnail is optional. Atomic write prevents readers
            # from using half-written files after interruption or disk failure.
            try:
                output = QSaveFile(str(thumbnail))
                if output.open(QIODevice.OpenModeFlag.WriteOnly):
                    if image.save(output, 'PNG', 50):
                        output.commit()
                    else:
                        output.cancelWriting()
            except (OSError, RuntimeError, ValueError, TypeError):
                pass
        return key, revision, image

    def _prune_thumbnails(self, keep, limit=512 * 1024 * 1024):
        if self._thumbnail_dir is None:
            return
        files = []
        for path in self._thumbnail_dir.glob('*.png'):
            try:
                if path not in keep:
                    path.unlink()
                else:
                    stat = path.stat()
                    files.append((stat.st_mtime_ns, stat.st_size, path))
            except OSError:
                continue
        total = sum(size for _, size, _ in files)
        for _, size, path in sorted(files):
            if total <= limit:
                break
            try:
                path.unlink()
                total -= size
            except OSError:
                pass

    def warm_local_assets(self, data_root, on_progress=None):
        """Prepare local thumbnail cache before the main window appears.

        Decode every indexed local UI asset, with frequently-used assets last
        so they survive memory pressure. No network I/O or repaint signals.
        """
        from ..services.affinity_item_links import AffinityItemLinkStore
        from ..services.calculator_account_state import INGREDIENT_IDS, PERMANENT_DISH_ITEMS
        ids = set(INGREDIENT_IDS.values()) | {i for i, _ in PERMANENT_DISH_ITEMS.values()}
        try:
            ids.update(AffinityItemLinkStore(data_root).resolved_links().values())
        except (OSError, ValueError, TypeError, KeyError):
            pass
        self._thumbnail_dir = Path(data_root) / 'remote-api-cache/ui-thumbnails-v1'
        try:
            self._thumbnail_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            self._thumbnail_dir = None
        plan = ui_asset_warmup_plan(data_root, ids, include_default_art=True)
        self.reserve(len(plan))
        keep = set()
        last = 0.0
        total = len(plan)
        if on_progress:
            on_progress(0, total)
        for index, (key, _priority) in enumerate(plan, 1):
            revision = self._file_revision(key)
            if revision != (0, 0):
                thumbnail = self._thumbnail_path(key, revision)
                if thumbnail is not None:
                    keep.add(thumbnail)
                if self._cache_revisions.get(key) != revision:
                    try:
                        _, actual, image = self._decode(key, revision, allow_download=False)
                    except (OSError, ValueError, RuntimeError):
                        image, actual = None, revision
                    if self._file_revision(key) == actual:
                        if image is not None and not image.isNull():
                            self._store_image(key, actual, image)
                        else:
                            self._remember_failure(key, actual)
            now = time.monotonic()
            if on_progress and (now - last >= 0.08 or index == total):
                on_progress(index, total)
                last = now
        self._prune_thumbnails(keep)
        return total

    def request(self, path: str | Path | None) -> None:
        if self._requests_suspended or not path:
            return
        key = str(path)
        if key in self._cache:
            self._cache.move_to_end(key)
            # Cached consumers can call get()/pixmap() synchronously.
            return
        if key in self._pending:
            return
        revision = self._file_revision(key)
        if self._failed.get(key) == revision:
            return
        self._pending.add(key)
        def decode():
            try:
                return self._decode(key, revision)
            except Exception:
                return key, self._file_revision(key), None
        try:
            run_worker(self.pool, decode, on_result=self._ready)
        except Exception:
            self._failed_ready(key, revision)

    def _store_image(self, key, revision, image):
        self.invalidate(key)
        self._cache[key] = image
        self._cache_revisions[key] = revision
        self._cache_bytes += image.sizeInBytes()
        while len(self._cache) > self.max_items or self._cache_bytes > self._max_cache_bytes:
            old_key = next(iter(self._cache))
            self.invalidate(old_key)

    def invalidate_changed(self):
        """Account-only refreshes retain decoded assets; changed files never do."""
        for key, revision in list(self._cache_revisions.items()):
            if self._file_revision(key) != revision:
                self.invalidate(key)
        for key, revision in list(self._failed.items()):
            if self._file_revision(key) != revision:
                self._failed.pop(key, None)

    def invalidate(self, path: str | Path | None = None) -> None:
        """Drop stale decoded/scaled data after an image is replaced on disk."""
        if path is None:
            self._cache.clear()
            self._cache_revisions.clear()
            self._cache_bytes = 0
            self._pixmaps.clear()
            self._failed.clear()
            return
        key = str(path)
        old = self._cache.pop(key, None)
        if old is not None:
            self._cache_bytes -= old.sizeInBytes()
        self._cache_revisions.pop(key, None)
        self._failed.pop(key, None)
        for cache_key in [k for k in self._pixmaps if k[0] == key]:
            self._pixmaps.pop(cache_key, None)

    def _remember_failure(self, key: str, revision: tuple[int, int]) -> None:
        self._failed[key] = revision
        self._failed.move_to_end(key)
        while len(self._failed) > self.max_items:
            self._failed.popitem(last=False)

    def _failed_ready(self, key: str, revision: tuple[int, int]) -> None:
        self._pending.discard(key)
        if self._requests_suspended:
            return
        self._remember_failure(key, revision)
        self.imageFailed.emit(key)

    def _ready(self, payload) -> None:
        key, revision, image = payload
        self._pending.discard(key)
        if self._requests_suspended:
            return
        # Extraction may replace a portrait while a decode is still running.
        # Never publish/cache pixels from the superseded file revision. Queue the
        # new revision instead; this also prevents a rare one-refresh stale image.
        if self._file_revision(key) != tuple(revision):
            self.invalidate(key)
            self.request(key)
            return
        if image is None or image.isNull():
            self._remember_failure(key, revision)
            self.imageFailed.emit(key)
            return
        self._store_image(key, tuple(revision), image)
        self.imageReady.emit(key, image)


def shared_portrait_loader(parent):
    """One loader per running main window; isolated dialogs retain a fallback."""
    app = QGuiApplication.instance()
    loader = getattr(app, '_gf2_portrait_loader', None)
    from shiboken6 import isValid
    return loader if isinstance(loader, PortraitLoader) and isValid(loader) else PortraitLoader(parent)
