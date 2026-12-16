"""Retained, keyboard-driven Cocoa media viewer for all editing surfaces."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event
from time import monotonic

import objc
from AppKit import (
    NSBackingStoreBuffered, NSBezierPath, NSButton, NSColor, NSCompositingOperationSourceOver,
    NSEventModifierFlagCommand, NSEventModifierFlagControl, NSEventModifierFlagOption,
    NSEventTypeKeyDown, NSEventTypeLeftMouseDown, NSEventTypeRightMouseDown,
    NSFont, NSFontAttributeName, NSForegroundColorAttributeName, NSImage, NSInsetRect, NSMakeRect,
    NSMakeSize, NSMenu, NSMenuItem, NSPointInRect, NSView, NSViewHeightSizable, NSViewMinXMargin, NSViewWidthSizable,
    NSWindow, NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskResizable, NSWindowStyleMaskTitled, NSWorkspace, NSZeroRect,
)
from Foundation import NSObject, NSRunLoop, NSRunLoopCommonModes, NSString, NSTimer, NSURL
from control_preview_cache import ThumbnailMemoryCache
from media_viewer_loading import VIDEO_SUFFIXES, load_viewer_image, load_viewer_metadata, neighbor_indexes, viewer_sort_order
from plot_metadata_utils import format_media_viewer_title
from window_lifecycle import WINDOW_REGISTRY

try:
    from AVFoundation import AVPlayer
    from AVKit import AVPlayerView, AVPlayerViewControlsStyleInline
except ImportError:
    AVPlayer = AVPlayerView = None


_IMAGE_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mycamino-viewer-image")
_METADATA_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mycamino-viewer-metadata")
_SORT_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mycamino-viewer-sort")
_FINDER_KEY = "f"
_COMMAND_MODIFIERS = NSEventModifierFlagCommand | NSEventModifierFlagControl | NSEventModifierFlagOption


def shared_media_viewer(owner):
    viewer = getattr(owner, "media_viewer", None)
    if viewer is None:
        viewer = CocoaMediaViewer.alloc().init()
        owner.media_viewer = viewer
    return viewer


def _read_image(path, dimension, cached, preview):
    with objc.autorelease_pool():
        return load_viewer_image(path, dimension, cached, preview)


class MediaViewerDelegate(NSObject):
    def windowShouldClose_(self, _window):
        self.controller.close_(None)
        return False

    def windowDidResize_(self, _notification):
        self.controller.resize_pending()


class MediaViewerWindow(NSWindow):
    def sendEvent_(self, event):
        # Handle these for the whole viewer, including when AVPlayerView owns focus.
        if self.handle_media_event(event):
            return
        objc.super(MediaViewerWindow, self).sendEvent_(event)

    @objc.python_method
    def handle_media_event(self, event):
        event_type = event.type()
        flags = event.modifierFlags()
        if event_type == NSEventTypeKeyDown:
            if not (flags & _COMMAND_MODIFIERS) and str(event.charactersIgnoringModifiers() or "").lower() == _FINDER_KEY:
                self.controller.revealInFinder_(None)
                return True
        elif event_type == NSEventTypeRightMouseDown or (
            event_type == NSEventTypeLeftMouseDown and flags & NSEventModifierFlagControl
        ):
            content = self.contentView()
            point = content.convertPoint_fromView_(event.locationInWindow(), None)
            if NSPointInRect(point, content.bounds()):
                NSMenu.popUpContextMenu_withEvent_forView_(self.controller.context_menu(), event, content)
                return True
        return False


class MediaViewerKeyView(NSView):
    def acceptsFirstResponder(self):
        return True

    def keyDown_(self, event):
        code = int(event.keyCode())
        key = str(event.charactersIgnoringModifiers() or "").lower()
        controller = self.controller
        if code in {123, 126}:
            controller.previous_(None)
        elif code in {124, 125}:
            controller.next_(None)
        elif key in {"q", "\x1b"}:
            controller.close_(None)
        elif key == "h":
            controller.toggleHelp_(None)
        elif key == "i":
            controller.toggleDetails_(None)
        elif key == "s":
            controller.toggleSort_(None)
        elif code in {36, 49} and controller.player is not None:
            controller.playPauseVideo_(None)
        else:
            objc.super(MediaViewerKeyView, self).keyDown_(event)

    def drawRect_(self, dirty_rect):
        controller = self.controller
        NSColor.blackColor().setFill()
        NSBezierPath.fillRect_(dirty_rect)
        bounds = self.bounds()
        image = controller.image
        if image is not None:
            size = image.size()
            scale = min(bounds.size.width / max(size.width, 1), bounds.size.height / max(size.height, 1))
            w, h = size.width * scale, size.height * scale
            image.drawInRect_fromRect_operation_fraction_(
                NSMakeRect((bounds.size.width - w) / 2, (bounds.size.height - h) / 2, w, h),
                NSZeroRect, NSCompositingOperationSourceOver, 1.0,
            )
        elif controller.message:
            self._draw_panel([controller.message], bounds)
        if controller.show_info and controller.item is not None:
            self._draw_panel(controller.info_lines(), bounds, bottom=True)
        if controller.show_help:
            lines = ["Left/Up: previous    Right/Down: next", "Space/Return: video play or pause",
                     "i: details    h: help    q / Esc: close",
                     f"{_FINDER_KEY}: reveal in Finder    Right-click: commands"]
            if controller.sortable:
                lines.append("s: sort by filename or date")
            self._draw_panel(lines, bounds)
        elif controller.sorting:
            self._draw_panel(["Preparing date order..."], bounds)
        elif monotonic() < controller.hint_until and not controller.message:
            self._draw_panel(["Arrow keys to browse. Right-click or press h for commands."], bounds)

    @objc.python_method
    def _draw_panel(self, lines, bounds, *, bottom=False):
        height = 16 + 17 * len(lines)
        rect = NSMakeRect(12, 12 if bottom else bounds.size.height - height - 12,
                          max(1, min(740, bounds.size.width - 24)), height)
        NSColor.colorWithCalibratedWhite_alpha_(0, .72).setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, 8, 8).fill()
        attrs = {NSForegroundColorAttributeName: NSColor.whiteColor(),
                 NSFontAttributeName: NSFont.systemFontOfSize_(13)}
        NSString.stringWithString_("\n".join(lines)).drawInRect_withAttributes_(NSInsetRect(rect, 9, 6), attrs)


class CocoaMediaViewer(NSObject):
    def init(self):
        self = objc.super(CocoaMediaViewer, self).init()
        if self is None:
            return None
        self.items = ()
        self.index = 0
        self.session = 0
        self.image = self.metadata = None
        self.player = self.player_view = None
        self.image_cache = ThumbnailMemoryCache(8)
        self.metadata_cache = ThumbnailMemoryCache(256)
        self.jobs = {}
        self.checked = {"image": set(), "metadata": set()}
        self.checked_at = {"image": {}, "metadata": {}}
        self.previews = SimpleQueue()
        self.timer = None
        self.selection_callback = None
        self.selection_due = self.resize_due = None
        self.video_due = None
        self.hint_until = 0
        self.sortable = self.sorting = self.sort_by_date = self.show_help = False
        self.show_info = True
        self.sort_job = self.sort_cancel = None
        self.message = ""
        style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        self.window = MediaViewerWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(220, 140, 960, 640), style, NSBackingStoreBuffered, False
        )
        self.window.controller = self
        self.window.setReleasedWhenClosed_(False)
        self.window.setContentMinSize_(NSMakeSize(460, 240))
        self.window_delegate = MediaViewerDelegate.alloc().init()
        self.window_delegate.controller = self
        self.window.setDelegate_(self.window_delegate)
        root = self.window.contentView()
        self.view = MediaViewerKeyView.alloc().initWithFrame_(NSMakeRect(0, 48, 960, 592))
        self.view.controller = self
        self.view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        root.addSubview_(self.view)
        for title, action, x, width in (
            ("Previous", "previous:", 12, 92), ("Open Externally", "openExternally:", 112, 132),
            ("Close", "close:", 252, 76), ("Next", "next:", 856, 92),
        ):
            button = NSButton.buttonWithTitle_target_action_(title, self, action)
            button.setFrame_(NSMakeRect(x, 10, width, 28))
            if title == "Next":
                button.setAutoresizingMask_(NSViewMinXMargin)
            root.addSubview_(button)
        return self

    @property
    def item(self):
        return self.items[self.index] if self.items else None

    @objc.python_method
    def context_menu(self):
        menu = NSMenu.alloc().initWithTitle_("Media Viewer")
        menu.setAutoenablesItems_(False)
        has_item = self.item is not None
        player = self.player

        def add(title, action, enabled=True):
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            item.setTarget_(self)
            item.setEnabled_(enabled)
            menu.addItem_(item)

        add("Previous (Left / Up)", "previous:", len(self.items) > 1)
        add("Next (Right / Down)", "next:", len(self.items) > 1)
        if has_item and self._is_video(self.item):
            title = "Pause Video" if player is not None and player.rate() else "Play Video"
            add(f"{title} (Space / Return)", "playPauseVideo:", player is not None)
        menu.addItem_(NSMenuItem.separatorItem())
        add("Open Externally", "openExternally:", has_item)
        add(f"Reveal in Finder ({_FINDER_KEY})", "revealInFinder:", has_item)
        menu.addItem_(NSMenuItem.separatorItem())
        add(("Hide" if self.show_info else "Show") + " Details (i)", "toggleDetails:", has_item)
        if self.sortable:
            add(("Sort by Filename" if self.sort_by_date else "Sort by Date") + " (s)", "toggleSort:", has_item)
        add(("Hide" if self.show_help else "Show") + " Help (h)", "toggleHelp:")
        add("Close (q / Esc)", "close:")
        return menu

    @objc.python_method
    def show_paths(self, paths, index=0, selection_callback=None):
        return self.show_items(({"path": path} for path in paths), index,
                               selection_callback=(lambda item: selection_callback(item["path"]))
                               if selection_callback is not None else None)

    @objc.python_method
    def show_items(self, items, index=0, *, selection_callback=None, sortable=False, prefix="Media"):
        items = tuple({**item, "path": Path(item["path"]).expanduser().absolute()} for item in items)
        if not items:
            return False
        self._invalidate_session()
        self.items = items
        self.index = max(0, min(int(index), len(items) - 1))
        self.selection_callback = selection_callback
        self.sortable, self.prefix = sortable, prefix
        self.direction = 1
        self.hint_until = monotonic() + 3
        self.dimension = self._target_dimension()
        self._select_current()
        if sortable:
            self._start_sort(self.sort_by_date)
        self.window.makeKeyAndOrderFront_(None)
        self.window.makeFirstResponder_(self.view)
        WINDOW_REGISTRY.presented(self.window)
        return True

    @objc.python_method
    def _target_dimension(self):
        size = self.view.bounds().size
        pixels = max(size.width, size.height) * self.window.backingScaleFactor()
        return max(512, min(2560, int((pixels + 255) // 256) * 256))

    @objc.python_method
    def resize_pending(self):
        if self.items:
            self.resize_due = monotonic() + .18
            self._ensure_timer()

    @objc.python_method
    def _is_video(self, item):
        return item.get("kind") == "video" or item["path"].suffix.lower() in VIDEO_SUFFIXES

    @objc.python_method
    def _select_current(self):
        nearby = neighbor_indexes(self.index, len(self.items), self.direction)
        paths = {self.items[index]["path"] for index in nearby}
        now = monotonic()
        for lane, keys in (("image", {(path, self.dimension) for path in paths}), ("metadata", paths)):
            self.checked[lane] = {key for key in keys if now - self.checked_at[lane].get(key, -100) < 1}
            self.checked_at[lane] = {key: self.checked_at[lane][key] for key in self.checked[lane]}
        self._stop_video()
        self.video_due = None
        self.image = self.metadata = None
        self.message = "Loading photo..."
        path = self.item["path"]
        cached = self.metadata_cache.get(path)
        if cached is not None:
            self.metadata = cached[1]
        if self._is_video(self.item):
            self.message = "Loading video..."
            self.video_due = now + .075
        else:
            cached = self.image_cache.get((path, self.dimension))
            if cached is not None and (cached[1] is not None or (path, self.dimension) in self.checked["image"]):
                self._apply_image(cached[1])
        self._update_title()
        self.view.setNeedsDisplay_(True)
        self.selection_due = monotonic() + .075
        for lane, (_session, key, future) in list(self.jobs.items()):
            current_key = (path, self.dimension) if lane == "image" else path
            if key != current_key and future.cancel():
                del self.jobs[lane]
        self._schedule_work()
        self._ensure_timer()

    @objc.python_method
    def _update_title(self):
        metadata = self.metadata
        self.window.setTitle_(format_media_viewer_title(
            self.prefix, self.item["path"], self.index, len(self.items),
            metadata.capture if metadata else "", metadata.short_place if metadata else "",
        ))

    @objc.python_method
    def info_lines(self):
        item = self.item
        meta = self.metadata
        lines = [str(item.get("name") or item["path"].name)]
        for label, key, fallback in (
            ("Date/time", "time", meta.capture if meta else ""),
            ("GPS", "gps", meta.gps if meta else ""),
            ("Place", "place", meta.place if meta else ""),
            ("Weather", "weather", meta.weather if meta else ""),
        ):
            value = item.get(key) or fallback
            if value:
                lines.append(f"{label}: {value}")
        return lines

    @objc.python_method
    def _schedule_work(self):
        for lane, worker in (("image", _IMAGE_WORKER), ("metadata", _METADATA_WORKER)):
            if lane in self.jobs:
                continue
            for index in neighbor_indexes(self.index, len(self.items), self.direction):
                item = self.items[index]
                path = item["path"]
                key = (path, self.dimension) if lane == "image" else path
                if key in self.checked[lane] or (lane == "image" and self._is_video(item)):
                    continue
                if lane == "image":
                    queue, session = self.previews, self.session
                    preview = (lambda raster: queue.put((session, key, raster))) if index == self.index else None
                    future = worker.submit(_read_image, path, self.dimension, self.image_cache.get(key), preview)
                else:
                    future = worker.submit(load_viewer_metadata, path, self.metadata_cache.get(key))
                self.jobs[lane] = (self.session, key, future)
                break

    @objc.python_method
    def _apply_image(self, raster):
        self.image = NSImage.alloc().initWithCGImage_size_(raster, NSMakeSize(0, 0)) if raster is not None else None
        self.message = "" if self.image is not None else "Photo unavailable. Try Open Externally."

    @objc.python_method
    def _ensure_timer(self):
        if self.timer is None:
            self.timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(.016, self, "pollViewer:", None, True)
            NSRunLoop.currentRunLoop().addTimer_forMode_(self.timer, NSRunLoopCommonModes)

    def pollViewer_(self, _timer):
        if not self.items:
            return
        now = monotonic()
        if self.resize_due is not None and now >= self.resize_due:
            self.resize_due = None
            self.dimension = self._target_dimension()
            self.checked["image"].clear()
            self.checked_at["image"].clear()
        path = self.item["path"]
        image_key = (path, self.dimension)
        if self.video_due is not None and now >= self.video_due:
            self.video_due = None
            self._show_video(path)
            self.view.setNeedsDisplay_(True)
        while True:
            try:
                session, key, preview = self.previews.get_nowait()
            except Empty:
                break
            if session == self.session and key == image_key and self.image is None:
                self._apply_image(preview)
                self.view.setNeedsDisplay_(True)
        for lane, (session, key, future) in list(self.jobs.items()):
            if not future.done():
                continue
            del self.jobs[lane]
            if session != self.session:
                continue
            self.checked[lane].add(key)
            self.checked_at[lane][key] = now
            try:
                result = future.result()
            except Exception:
                result = (None, None)
            if lane == "image":
                self.image_cache.put(key, result)
                if key == image_key:
                    self._apply_image(result[1])
                    self.view.setNeedsDisplay_(True)
            elif result[1] is not None:
                self.metadata_cache.put(key, result)
                if key == path:
                    self.metadata = result[1]
                    self._update_title()
                    self.view.setNeedsDisplay_(True)
        if self.sort_job is not None and self.sort_job.done():
            self._finish_sort()
        if self.hint_until and now >= self.hint_until:
            self.hint_until = 0
            self.view.setNeedsDisplay_(True)
        if self.selection_due is not None and now >= self.selection_due:
            self.selection_due = None
            if self.selection_callback is not None:
                session = self.session
                self.selection_callback(self.item)
                if session != self.session:
                    return
        self._schedule_work()
        if not (self.jobs or self.sort_job or self.resize_due or self.selection_due or self.video_due or self.hint_until):
            self.timer.invalidate()
            self.timer = None

    @objc.python_method
    def _start_sort(self, by_date):
        if self.sort_cancel is not None:
            self.sort_cancel.set()
            self.sort_job.cancel()
        self.sort_cancel = Event()
        self.sorting = by_date
        self.sort_job = _SORT_WORKER.submit(viewer_sort_order, self.items, by_date, self.sort_cancel)
        self._ensure_timer()
        self.view.setNeedsDisplay_(True)

    @objc.python_method
    def _finish_sort(self):
        future, self.sort_job = self.sort_job, None
        self.sort_cancel = None
        self.sorting = False
        try:
            order = future.result()
        except Exception:
            order = ()
        if order:
            self.index = order.index(self.index)
            self.items = tuple(self.items[index] for index in order)
            self.checked = {"image": set(), "metadata": set()}
            self.checked_at = {"image": {}, "metadata": {}}
            self._update_title()
        self.view.setNeedsDisplay_(True)

    @objc.IBAction
    def toggleSort_(self, _sender):
        if self.sortable and self.items:
            self.sort_by_date = not self.sort_by_date
            self._start_sort(self.sort_by_date)

    @objc.python_method
    def _stop_video(self):
        if self.player is not None:
            self.player.pause()
            if hasattr(self.player, "cancelPendingPrerolls"):
                self.player.cancelPendingPrerolls()
        if self.player_view is not None:
            self.player_view.setPlayer_(None)
            self.player_view.removeFromSuperview()
        self.player = self.player_view = None

    @objc.python_method
    def _show_video(self, path):
        self.message = "Video preview unavailable. Use Open Externally."
        if AVPlayer is None or AVPlayerView is None:
            return
        try:
            self.player = AVPlayer.playerWithURL_(NSURL.fileURLWithPath_(str(path)))
            size = self.view.bounds().size
            self.player_view = AVPlayerView.alloc().initWithFrame_(NSMakeRect(12, 132, size.width - 24, size.height - 144))
            self.player_view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            self.player_view.setControlsStyle_(AVPlayerViewControlsStyleInline)
            self.player_view.setShowsFullScreenToggleButton_(True)
            self.player_view.setPlayer_(self.player)
            self.view.addSubview_(self.player_view)
            self.message = ""
        except Exception:
            self._stop_video()

    @objc.IBAction
    def playPauseVideo_(self, _sender):
        if self.player is not None:
            if self.player.rate():
                self.player.pause()
            else:
                self.player.play()

    @objc.python_method
    def _step(self, direction):
        if self.items:
            self.direction = direction
            self.index = (self.index + direction) % len(self.items)
            self._select_current()

    @objc.IBAction
    def previous_(self, _sender):
        self._step(-1)

    @objc.IBAction
    def next_(self, _sender):
        self._step(1)

    @objc.IBAction
    def openExternally_(self, _sender):
        if self.item is not None:
            NSWorkspace.sharedWorkspace().openFile_(str(self.item["path"]))

    @objc.IBAction
    def revealInFinder_(self, _sender):
        if (item := self.item) is not None:
            url = NSURL.fileURLWithPath_(str(item["path"]))
            NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_([url])

    @objc.IBAction
    def toggleDetails_(self, _sender):
        self.show_info = not self.show_info
        self.view.setNeedsDisplay_(True)

    @objc.IBAction
    def toggleHelp_(self, _sender):
        self.show_help = not self.show_help
        self.view.setNeedsDisplay_(True)

    @objc.python_method
    def _invalidate_session(self):
        self.session += 1
        for _, _, future in self.jobs.values():
            future.cancel()
        self.jobs.clear()
        self.checked = {"image": set(), "metadata": set()}
        self.checked_at = {"image": {}, "metadata": {}}
        self.previews = SimpleQueue()
        if self.sort_cancel is not None:
            self.sort_cancel.set()
            self.sort_job.cancel()
        self.sort_job = self.sort_cancel = None
        self.sorting = False
        self.selection_due = self.resize_due = None
        self.video_due = None
        self._stop_video()

    @objc.python_method
    def reset(self):
        self.close_(None)
        self.image_cache.clear()
        self.metadata_cache.clear()
        self.sort_by_date = False

    @objc.IBAction
    def close_(self, _sender):
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        self._invalidate_session()
        self.items = ()
        self.image = self.metadata = None
        self.selection_callback = None
        self.window.orderOut_(None)
        WINDOW_REGISTRY.dismiss(self.window)
