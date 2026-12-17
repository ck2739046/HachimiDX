from ..backends.models import Choice
from .backend_report import details, label, render


def select(ui, reports) -> Choice | None:
    print("\n" + ui.tr("summary"))
    for report in reports:
        render(ui, report)
    options = [report for report in reports if report.groups]
    names = [label(report.backend) for report in options]
    index = ui.choose(
        ui.tr("backend"), names, note=ui.tr("recommend", backend=names[0])
    )
    if index is None:
        return None
    report = options[index]
    groups = report.groups
    builds = list(groups)
    if len(builds) == 1:
        return Choice(report.backend, builds[0])
    labels = [
        build + "\n    " + "\n    ".join(details(ui, card) for card in groups[build])
        for build in builds
    ]
    index = ui.choose(ui.tr("build"), labels)
    return Choice(report.backend, builds[index]) if index is not None else None
