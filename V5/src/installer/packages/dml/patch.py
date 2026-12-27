import shutil
from pathlib import Path

from shared.op_result import OpResult, err, ok

from ..pip_runner import Runner

# 两份补丁都以文件名保存，目标路径相对于 ultralytics 包目录。
TARGETS = ("nn/backends/onnx.py", "engine/exporter.py")

# 由 3.11 返回实际安装位置，避免把主环境的 site-packages 路径套到推理环境。
LOCATE = """
import importlib.metadata as md
import json

distribution = md.distribution("ultralytics")
package_dir = distribution.locate_file("ultralytics").resolve()
print(json.dumps(str(package_dir)))
"""


def sources(restore: bool = False) -> tuple[Path, ...]:
    folder_name = "original" if restore else "modified"
    source_dir = Path(__file__).parent / folder_name
    return tuple(source_dir / Path(target).name for target in TARGETS)


def patch(runner: Runner, *, restore: bool = False) -> OpResult[None]:
    """安装 DML 时覆盖两个文件，重装后端前用相同的流程恢复原件。"""
    exe = runner.layout.inference_python_exe
    location_result = runner.query(exe, LOCATE)
    if not location_result.is_ok:
        return location_result

    # 限制在当前推理环境内，防止误改用户单独安装的 Ultralytics。
    location = location_result.value
    if not isinstance(location, str) or not Path(location).is_relative_to(exe.parent):
        return err(
            "Unexpected Ultralytics directory",
            code="dml.patch.invalid_ultralytics_directory",
            error_raw=location,
        )

    # 两对文件齐全后才开始复制，避免第二个文件缺失时只改了一半。
    package_dir = Path(location)
    copies = []
    for source, relative_path in zip(sources(restore), TARGETS):
        destination = package_dir / relative_path
        for path in (source, destination):
            if not path.is_file():
                return err(
                    f"Missing {path}",
                    code="shared.file.not_found",
                    path=path,
                    error_raw=path,
                )
        copies.append((source, destination))

    # 应用和恢复使用同一组目标路径，只切换复制来源。
    for source, destination in copies:
        try:
            shutil.copyfile(source, destination)
        except OSError as exc:
            return err(
                "DML copy failed",
                code="dml.patch.replace_file_failed",
                path=destination,
                error_raw=(source, destination, exc),
            )
    return ok()
