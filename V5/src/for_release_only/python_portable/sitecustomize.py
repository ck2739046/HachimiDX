# sitecustomize.py

# 本文件共做 3 件事：
#   1) 禁用并移除用户级 site-packages（user site），避免用户机器上其它 Python 装的包混入
#   2) 仅 Python 3.11 + Windows：把 legacy TensorRT 运行时和 PyTorch CUDA 的 DLL 目录
#      加入 DLL 搜索路径
#   3) 把 pip 缓存固定到当前环境内的 pip-cache/，不写用户目录

import os
import site
import sys
from pathlib import Path

# 用户包隔离逻辑参考 PythonEmbed4Win.ps1
# https://github.com/jtmoon79/PythonEmbed4Win/blob/1b67a74d1289893c907b9d69a0ba4535f847c3b8/PythonEmbed4Win.ps1


def _disable_user_site() -> None:
    """防止用户电脑上的同名包或 usercustomize 影响便携环境。"""
    site.ENABLE_USER_SITE = False

    # site.py 在加载本文件之前可能已经加入过用户目录。
    # 同时比较原路径和解析链接后的实际路径，保留其他目录的顺序。
    user_site = site.USER_SITE
    if user_site is None:
        return

    user_site_paths = {user_site, os.path.realpath(user_site)}
    kept_paths = []
    for entry in sys.path:
        if entry in user_site_paths or os.path.realpath(entry) in user_site_paths:
            continue
        kept_paths.append(entry)
    sys.path[:] = kept_paths


def _find_runtime_dirs(python_root: Path) -> list[Path]:
    """根据安装器部署的 current.txt 找到旧版 TensorRT 和配套 Torch 的 DLL。"""
    runtime_root = (python_root / "tensorrt_runtime").resolve()
    marker = runtime_root / "current.txt"
    if not marker.is_file():
        return []

    # 例如 8.6.1.6。版本号会拼进目录名，只允许三段或四段数字。
    version = marker.read_text(encoding="utf-8").strip()
    parts = version.split(".")
    if len(parts) not in (3, 4) or not all(part.isdigit() for part in parts):
        return []

    runtime_lib = (runtime_root / version / "lib").resolve()
    if not runtime_lib.is_relative_to(runtime_root) or not runtime_lib.is_dir():
        return []

    # 只有 3.11 推理环境使用此布局。Torch 的 lib 目录提供共用的 CUDA DLL。
    directories = [runtime_lib]
    torch_lib = python_root / "Lib/site-packages/torch/lib"
    if torch_lib.is_dir():
        directories.append(torch_lib.resolve())
    return directories


def _prepend_missing_dirs(directories: list[Path]) -> None:
    """只修改本进程及其子进程使用的 PATH，保留已有目录的位置。"""
    current_path = os.environ.get("PATH", "")
    existing = set()
    for entry in current_path.split(os.pathsep):
        if entry:
            existing.add(os.path.normcase(os.path.normpath(entry)))

    missing = []
    for directory in directories:
        path = str(directory)
        normalized = os.path.normcase(os.path.normpath(path))
        if normalized not in existing:
            missing.append(path)

    if not missing:
        return
    if current_path:
        missing.append(current_path)
    os.environ["PATH"] = os.pathsep.join(missing)


_python_root = Path(__file__).resolve().parent

# 1. 两套环境都禁用用户级包。
_disable_user_site()

# 2. 只有 Windows 上的 3.11 需要额外注册 DLL 目录。
# 句柄必须保留在模块中，随局部变量一起回收会导致搜索目录失效。
__tensorrt_dll_directories = []
if (
    os.name == "nt"
    and sys.version_info[:2] == (3, 11)
    and hasattr(os, "add_dll_directory")
):
    try:
        _dll_dirs = _find_runtime_dirs(_python_root)
        if _dll_dirs:
            _prepend_missing_dirs(_dll_dirs)
            for _directory in _dll_dirs:
                _handle = os.add_dll_directory(str(_directory))
                __tensorrt_dll_directories.append(_handle)
    except (OSError, ValueError):
        # 可选运行库不可读时仍允许启动 Python，安装器会另行检查 Builder。
        pass

# 3. 每套解释器使用自己的下载缓存，避免 pip 写入用户目录。
os.environ["PIP_CACHE_DIR"] = str((_python_root / "pip-cache").resolve())
