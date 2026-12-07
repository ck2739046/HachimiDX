from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..ui_style import UI_Style
from .divider import create_vertical_divider
from .label import create_label

# 行内多个控件之间的间距；label 到控件之间另由 label_gap 控制
_ROW_ITEM_SPACING = 5

# 列与列之间的间距（竖分隔线两侧各 18px；不画线时两段合成 36px）
_COLUMN_GAP = 18


class ParamColumns(QWidget):
    """
    参数列容器：等宽多列（列间距 18px，可选竖分隔线）+ 每列 label 宽度对齐。

    Args:
        cols: 列数（必需，无默认值）
        label_gap: label 与右侧控件之间的距离（px，可选，默认 15）
        show_divider: 列间是否绘制竖分隔线（可选，默认 True）
        parent: 父控件

    Usage:
        columns = ParamColumns(cols=3)                       # 默认带竖线
        columns = ParamColumns(cols=3, show_divider=False)   # 不带竖线
        row = columns.add_row(0, label, control, help_icon)
        columns.apply()  # 所有行加完后调用，按列对齐 label 宽度
    """

    def __init__(
        self,
        cols: int,
        label_gap: int = 15,
        show_divider: bool = True,
        parent=None,
    ):
        super().__init__(parent)

        if cols <= 0:
            raise ValueError("cols must be greater than 0")

        self._label_gap = max(0, int(label_gap))
        self._show_divider = show_divider
        self._columns: list[QWidget] = []
        self._bodies: list[QWidget] = []
        self._body_layouts: list[QVBoxLayout] = []
        self._labels: list[list[QLabel]] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        for index in range(cols):
            column = QWidget()
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(UI_Style.row_spacing)

            body = QWidget()
            body_layout = QVBoxLayout(body)
            body_layout.setContentsMargins(0, 0, 0, 0)
            body_layout.setSpacing(UI_Style.row_spacing)
            column_layout.addWidget(body)
            column_layout.addStretch()

            if index:
                layout.addSpacing(_COLUMN_GAP)
                if self._show_divider:
                    layout.addWidget(create_vertical_divider())
                layout.addSpacing(_COLUMN_GAP)
            layout.addWidget(column, 1)

            self._columns.append(column)
            self._bodies.append(body)
            self._body_layouts.append(body_layout)
            self._labels.append([])

    def column(self, index: int) -> QWidget:
        """第 index 列的整列容器（含底部 stretch）。"""
        return self._columns[index]

    def body(self, index: int) -> QWidget:
        """第 index 列的行内容区（不含底部 stretch，适合作为 overlay 的父控件）。"""
        return self._bodies[index]

    def add_row(
        self,
        index: int,
        label: QLabel | str | None = None,
        *widgets,
        add_stretch: bool = True,
    ) -> QWidget:
        """
        往第 index 列加一行：label + label_gap + 若干控件。

        Args:
            index: 列下标
            label: QLabel、str（会用 create_label 创建）或 None（无 label 行，控件从列首开始）
            *widgets: 行内控件（如输入框、帮助图标），控件之间保持 5px
            add_stretch: 行尾是否加 stretch（默认 True，控件左对齐）

        Returns:
            QWidget: 行容器，供页面按需显隐
        """
        body_layout = self._body_layouts[index]

        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(_ROW_ITEM_SPACING)

        if label is not None:
            if not isinstance(label, QLabel):
                label = create_label(str(label))
            row_layout.addWidget(label)

            extra_gap = self._label_gap - _ROW_ITEM_SPACING
            if extra_gap > 0:
                row_layout.addSpacing(extra_gap)
            self._labels[index].append(label)

        for widget in widgets:
            row_layout.addWidget(widget)
        if add_stretch:
            row_layout.addStretch()

        body_layout.addWidget(row)
        return row

    def apply(self) -> None:
        """所有行加完后调用：每列取本列最宽的 label，统一该列 label 宽度。"""
        for labels in self._labels:
            if not labels:
                continue

            for label in labels:
                # 否则 sizeHint 还是样式表生效前的默认字体宽度
                label.ensurePolished()
            width = max(label.sizeHint().width() for label in labels)
            for label in labels:
                label.setFixedWidth(width)
