"""Lazy, shared-cache item thumbnails for Qt controls; missing assets stay blank."""
from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QComboBox, QLabel, QStyledItemDelegate


ICON_PATH_ROLE = Qt.ItemDataRole.UserRole + 1


class StableIconRows(QStyledItemDelegate):
    def __init__(self, parent, edge):
        super().__init__(parent)
        self.edge = edge

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(max(size.height(), self.edge + 6))
        return size


class CompactComboBox(QComboBox):
    """Bound native dropdown even when the style ignores maxVisibleItems."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMaxVisibleItems(10)
        self.view().setMaximumHeight(360)
        self.view().setTextElideMode(Qt.TextElideMode.ElideRight)
        if hasattr(self.view(), 'setUniformItemSizes'):
            self.view().setUniformItemSizes(True)

    def showPopup(self):
        super().showPopup()
        popup = self.view().window()
        if popup == self.window():
            return
        screen = self.screen().availableGeometry()
        width = min(max(self.width(), 300), 760, screen.width())
        height = min(popup.height(), 380, screen.height())
        popup.resize(width, height)
        popup.move(max(screen.left(), min(popup.x(), screen.right()-width+1)),
                   max(screen.top(), min(popup.y(), screen.bottom()-height+1)))


class AssetComboBox(CompactComboBox):
    """Load the selected item and visible popup rows, not the entire inventory."""
    def __init__(self, loader, parent=None, *, edge=36, preload_all=False):
        super().__init__(parent)
        self.loader = loader
        self.preload_all = preload_all
        self._icon_versions = {}
        self.view().setItemDelegate(StableIconRows(self.view(), edge))
        self.setIconSize(QSize(edge, edge))
        self.setMinimumHeight(edge + 8)
        self.currentIndexChanged.connect(self.refresh_icons)
        loader.imageReady.connect(self._ready)
        self.view().viewport().installEventFilter(self)
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.setInterval(30)
        self._scroll_timer.timeout.connect(self.refresh_icons)
        self.view().verticalScrollBar().valueChanged.connect(lambda _: self._scroll_timer.start())

    def clear(self):
        self._icon_versions.clear()
        super().clear()

    def add_asset(self, text, data, path=None):
        self.addItem(text, data)
        self.setItemData(self.count()-1, str(path or ''), ICON_PATH_ROLE)
        if self.currentIndex() == self.count()-1:
            self.refresh_icons()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_icons()

    def showPopup(self):
        super().showPopup()
        self.refresh_icons()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize):
            QTimer.singleShot(0, self.refresh_icons)
        return super().eventFilter(obj, event)

    def _visible_rows(self):
        if self.preload_all:
            return range(self.count())
        rows = {self.currentIndex()}
        view = self.view()
        if view.isVisible():
            first = view.indexAt(QPoint(1, 1)).row()
            last = view.indexAt(QPoint(1, max(1, view.viewport().height()-2))).row()
            if first >= 0:
                rows.update(range(first, min(self.count(), (last if last >= first else first+15)+1)))
        return (i for i in rows if 0 <= i < self.count())

    def refresh_icons(self, *_):
        for i in self._visible_rows():
            path = self.itemData(i, ICON_PATH_ROLE)
            pix = self.loader.pixmap(path, self.iconSize()) if path else None
            if pix is not None:
                self._set_icon(i, path, pix)
            elif self._icon_versions.get(i, (None,))[0] != path:
                self._icon_versions.pop(i, None)
                if not self.itemIcon(i).isNull():
                    self.setItemIcon(i, QIcon())

    def _set_icon(self, i, path, pix):
        version = (path, pix.cacheKey())
        if self._icon_versions.get(i) != version or self.itemIcon(i).isNull():
            self._icon_versions[i] = version
            self.setItemIcon(i, QIcon(pix))

    def _ready(self, path, _image):
        if not self.preload_all and not self.isVisible() and not self.view().isVisible():
            return
        for i in self._visible_rows():
            if self.itemData(i, ICON_PATH_ROLE) == path:
                pix = self.loader.pixmap(path, self.iconSize())
                if pix is not None:
                    self._set_icon(i, path, pix)


class TreeAssetIcons(QObject):
    """Only request icons for on-screen tree rows; scrolling loads the next rows."""
    def __init__(self, tree, loader, size=QSize(36, 36)):
        super().__init__(tree)
        self.tree, self.loader = tree, loader
        tree.setIconSize(size)
        # A blank first row must not force every icon row to its height.
        tree.setItemDelegate(StableIconRows(tree, size.height()))
        tree.setUniformRowHeights(True)
        tree.viewport().installEventFilter(self)
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.setInterval(30)
        self._scroll_timer.timeout.connect(self.refresh)
        tree.verticalScrollBar().valueChanged.connect(lambda _: self._scroll_timer.start())
        tree.itemExpanded.connect(self.refresh)
        tree.itemCollapsed.connect(self.refresh)
        loader.imageReady.connect(self._ready)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize):
            QTimer.singleShot(0, self.refresh)
        return super().eventFilter(obj, event)

    def _visible_items(self):
        tree = self.tree
        if not tree.isVisible():
            return
        item = tree.itemAt(1, 1)
        while item is not None and tree.visualItemRect(item).top() < tree.viewport().height():
            yield item
            item = tree.itemBelow(item)

    def _set_icon(self, item, path, pix):
        token = (str(path), int(pix.cacheKey()))
        if item.data(0, ICON_PATH_ROLE + 100) != list(token) or item.icon(0).isNull():
            item.setData(0, ICON_PATH_ROLE + 100, list(token))
            item.setIcon(0, QIcon(pix))

    def refresh(self, *_):
        for item in self._visible_items():
            path = item.data(0, ICON_PATH_ROLE)
            if path:
                pix = self.loader.pixmap(path, self.tree.iconSize())
                if pix is not None:
                    self._set_icon(item, path, pix)

    def _ready(self, path, _image):
        for item in self._visible_items():
            if item.data(0, ICON_PATH_ROLE) == path:
                pix = self.loader.pixmap(path, self.tree.iconSize())
                if pix is not None:
                    self._set_icon(item, path, pix)


class AssetLabel(QLabel):
    """Small optional thumbnail; no placeholder that could be mistaken for an item."""
    def __init__(self, loader, path, parent=None, *, edge=32):
        super().__init__(parent)
        self.loader, self.path = loader, str(path or '')
        self.setFixedSize(edge, edge)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        loader.imageReady.connect(self._ready)
        self._ready(self.path, None)

    def _ready(self, path, _image):
        if not self.path or path != self.path:
            return
        pix = self.loader.pixmap(path, self.size())
        if pix is not None:
            self.setPixmap(pix)
