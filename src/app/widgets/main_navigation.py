from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QEvent, QModelIndex, QPoint, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QListView,
    QStackedWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QWidget,
)
from PyQt6ElaWidgetTools import (
    ElaIconType,
    ElaNavigationBar,
    ElaNavigationType,
    ElaThemeType,
    ElaToolTip,
    eApp,
    eTheme,
)

from src.core.schemas.op_result import OpResult, err, ok

from ..ui_style import UI_Style

_NAV_SCALE = 1.15


class _ScaledNavigationDelegate(QStyledItemDelegate):
    """按 Ela 原尺寸绘制，再由 QPainter 同比例放大图标、背景和指示条。"""

    def __init__(self, view: QTreeView | QListView) -> None:
        super().__init__(view)
        self._native = view.itemDelegate()

    def sizeHint(self, option, index):
        return self._native.sizeHint(option, index) * _NAV_SCALE

    def paint(self, painter, option, index) -> None:
        native_option = QStyleOptionViewItem(option)
        native_option.rect.moveTo(0, 0)
        native_option.rect.setSize(option.rect.size() / _NAV_SCALE)
        painter.save()
        try:
            painter.translate(option.rect.topLeft())
            painter.scale(_NAV_SCALE, _NAV_SCALE)
            self._native.paint(painter, native_option, index)
        finally:
            painter.restore()


class _CenteredFooterDelegate(_ScaledNavigationDelegate):
    """保留 Ela 底栏背景和指示条，按整行宽度居中绘制图标。"""

    def __init__(self, view: QListView) -> None:
        super().__init__(view)
        self.items: list[tuple[str, ElaIconType.IconName]] = []

    def paint(self, painter, option, index) -> None:
        super().paint(painter, option, index)
        if index.row() >= len(self.items):
            return
        _, icon = self.items[index.row()]
        if icon == ElaIconType.IconName.None_:
            return

        font = QFont("ElaAwesome")
        font.setPixelSize(eApp.getFontPixelSize() + 4)
        rect = QRectF(
            0, 0, option.rect.width() / _NAV_SCALE, option.rect.height() / _NAV_SCALE
        )
        text_color = eTheme.getThemeColor(
            eTheme.getThemeMode(), ElaThemeType.ThemeColor.BasicText
        )
        painter.save()
        try:
            painter.translate(option.rect.topLeft())
            painter.scale(_NAV_SCALE, _NAV_SCALE)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            painter.setFont(font)
            painter.setPen(text_color)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, chr(icon.value))
        finally:
            painter.restore()


class MainNavigation(ElaNavigationBar):
    """固定为图标模式，保留 Ela 自己的页面选择和指示条动画。"""

    def __init__(self, stack: QStackedWidget) -> None:
        super().__init__()
        self._stack = stack
        self._targets: dict[str, QWidget | Callable[[], None]] = {}
        self.navigationNodeClicked.connect(self._on_navigation)

        colors = UI_Style.COLORS
        self.setIsTransparent(True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            f"MainNavigation {{ background-color: {colors['nav_bg']}; }}"
        )

        # Ela 用这两个主题色绘制导航项的选中、悬停和按下状态。
        dark = ElaThemeType.ThemeMode.Dark
        theme_colors = ElaThemeType.ThemeColor
        eTheme.setThemeColor(
            dark, theme_colors.BasicHoverAlpha, QColor(colors["nav_selected"])
        )
        eTheme.setThemeColor(
            dark, theme_colors.BasicPressAlpha, QColor(colors["accent"])
        )

        self.setUserInfoCardVisible(False)
        self.setIsAllowPageOpenInNewWindow(False)
        self.setDisplayMode(ElaNavigationType.NavigationDisplayMode.Compact, False)

        # Compact 模式分别固定了导航栏和两个内部视图的宽度。
        self.setFixedWidth(round(self.width() * _NAV_SCALE))
        self._tree = self.findChild(QTreeView)
        self._footer = self.findChild(QListView)
        for view in (self._tree, self._footer):
            view.setFixedWidth(self.width())
        self._tree.setItemDelegate(_ScaledNavigationDelegate(self._tree))
        self._footer_delegate = _CenteredFooterDelegate(self._footer)
        self._footer.setItemDelegate(self._footer_delegate)

        # Compact 模式下底栏条目只显示图标，名称由悬停提示给出；Ela 只给整块
        # 底栏挂了一个提示，因此这里按当前悬停的行切换文字。
        self._footer_viewport = self._footer.viewport()
        self._footer_viewport.setMouseTracking(True)
        self._footer_tooltip = ElaToolTip(self._footer_viewport)
        self._footer_viewport.installEventFilter(self)

        # Ela 0.14.1 的底栏委托固定绘制横线，选中背景从第 2 像素起绘制。
        cover = QWidget(self._footer_viewport)
        cover.setGeometry(0, 0, self.width(), 2)
        cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        cover.setStyleSheet(f"background-color: {UI_Style.COLORS['nav_bg']};")

    def add_page(
        self,
        title: str,
        page: QWidget,
        icon: ElaIconType.IconName | Path,
        *,
        footer: bool = False,
    ) -> OpResult:
        native_icon = ElaIconType.IconName.None_ if isinstance(icon, Path) else icon
        if footer:
            result, key = self.addFooterNode(title, page, 0)
        else:
            result = self.addPageNode(title, page, native_icon)
            key = page.property("ElaPageKey")
        if result != ElaNavigationType.NodeResult.Success or not key:
            return err(f"Failed to add navigation page: {title}", error_raw=result)

        self._targets[key] = page
        self._stack.addWidget(page)
        if footer:
            self._append_footer_item(title, native_icon)
        if isinstance(icon, Path):
            self._set_svg_icon(self._footer if footer else self._tree, icon)
        return ok()

    def add_footer_action(
        self, title: str, icon: ElaIconType.IconName, callback: Callable[[], None]
    ) -> OpResult:
        """底栏动作只调用回调，不改变当前页面。"""
        result, key = self.addFooterNode(title, 0)
        if result != ElaNavigationType.NodeResult.Success or not key:
            return err(f"Failed to add navigation action: {title}", error_raw=result)
        self._targets[key] = callback
        self._append_footer_item(title, icon)
        return ok()

    def navigate_to(self, page: QWidget) -> None:
        key = page.property("ElaPageKey")
        if key and self._targets.get(key) is page:
            self.navigation(key, False)

    def _on_navigation(self, _node_type, key: str, _is_route_back: bool) -> None:
        target = self._targets.get(key)
        if isinstance(target, QWidget):
            self._stack.setCurrentWidget(target)
        elif target is not None:
            target()

    def _append_footer_item(self, title: str, icon: ElaIconType.IconName) -> None:
        self._footer_delegate.items.append((title, icon))
        self._footer.setFixedHeight(
            self._footer.sizeHintForRow(0) * self._footer.model().rowCount()
        )

    @staticmethod
    def _set_svg_icon(view: QTreeView | QListView, icon: Path) -> None:
        # Ela 节点仅接受字体图标。让 SVG 随行滚动，鼠标交互交给原生视图。
        model = view.model()
        layer = QWidget()
        layer.setStyleSheet("background: transparent;")
        layer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QHBoxLayout(layer)
        layout.setContentsMargins(0, 0, 0, 0)
        svg = QSvgWidget(str(icon))
        svg.setFixedSize(24, 24)
        layout.addWidget(svg, 0, Qt.AlignmentFlag.AlignCenter)
        view.setIndexWidget(model.index(model.rowCount() - 1, 0), layer)
        layer.setAutoFillBackground(False)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Enter:
            # 鼠标直接移到底栏时，收掉主列表上一个条目的原生提示。
            native_tooltip = self._tree.findChild(QWidget, "ElaToolTip")
            if native_tooltip is not None:
                native_tooltip.hide()
        if watched is self._footer_viewport and event.type() in (
            QEvent.Type.Enter,
            QEvent.Type.MouseMove,
            QEvent.Type.HoverMove,
        ):
            self._update_footer_tooltip(event.position().toPoint())
        return super().eventFilter(watched, event)

    def _update_footer_tooltip(self, pos: QPoint) -> None:
        index = self._footer.indexAt(pos)
        if not index.isValid() or index.row() >= len(self._footer_delegate.items):
            return
        tooltip, _ = self._footer_delegate.items[index.row()]
        if self._footer_tooltip.getToolTip() == tooltip:
            return
        self._footer_tooltip.setToolTip(tooltip)
        self._footer_tooltip.adjustSize()

    def add_separator(self) -> OpResult:
        # Ela 0.14.1 在 Compact 模式隐藏分类行，复用这一行的原生高度放分隔线。
        view = self._tree
        row = view.model().rowCount()
        result, _ = self.addCategoryNode("")
        if result != ElaNavigationType.NodeResult.Success:
            return err("Failed to add navigation separator", error_raw=result)
        view.setRowHidden(row, QModelIndex(), False)
        separator = QWidget()
        separator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        separator.setStyleSheet(f"background-color: {UI_Style.COLORS['nav_bg']};")
        layout = QHBoxLayout(separator)
        layout.setContentsMargins(0, 0, 0, 0)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedSize(round(18 * _NAV_SCALE), 1)
        line.setStyleSheet(f"color: {UI_Style.COLORS['light_grey']};")
        layout.addWidget(line, 0, Qt.AlignmentFlag.AlignCenter)
        view.setIndexWidget(view.model().index(row, 0), separator)
        return ok()
