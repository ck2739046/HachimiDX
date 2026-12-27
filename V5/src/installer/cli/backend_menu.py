from ..backends.models import Choice, Report
from .backend_report import (
    format_backend_name,
    format_device_details,
    show_backend_report,
)
from .color import cyan


def select_backend(ui, reports: list[Report]) -> Choice | None:
    """先选后端。同一后端有多组可用依赖时，再询问用户要安装哪一组。"""
    # 摘要包含不可用的后端，菜单只列可用项。CPU 保证至少有一项。
    ui.separator()
    ui.line(ui.tr("backend.report.title"), cyan)
    available_reports = []
    for report in reports:
        ui.line()
        show_backend_report(ui, report)
        if report.available:
            available_reports.append(report)

    # 按推荐顺序保留可用报告，让菜单索引始终能对应到同一份设备信息。
    backend_names = [
        format_backend_name(report.backend) for report in available_reports
    ]
    backend_index = ui.choose(
        ui.tr("menu.backend.title"),
        backend_names,
        recommendation=ui.tr("menu.backend.recommendation"),
    )
    if backend_index is None:
        return None

    selected_report = available_reports[backend_index]
    # 多张卡可能共用一套依赖。只有构建版本不同时才需要第二次选择。
    devices_by_build = selected_report.groups
    builds = list(devices_by_build)
    if len(builds) == 1:
        return Choice(selected_report.backend, builds[0])

    # 每组只占一个选项，下面缩进列出所有适用的显卡。
    build_options = []
    for build, cards in devices_by_build.items():
        lines = [build.value]
        for card in cards:
            lines.append(format_device_details(ui, card))
        build_options.append("\n".join(lines))

    build_index = ui.choose(ui.tr("menu.backend.choose_dependency_set"), build_options)
    if build_index is None:
        return None
    return Choice(selected_report.backend, builds[build_index])
