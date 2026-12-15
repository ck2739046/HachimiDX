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


# ---------------------------------------------------------------------------
# 1) 禁用并移除用户级 site-packages（user site）
#    Windows 上的用户级目录是 %APPDATA%\Python\Python3xx\site-packages。
#    不隔离的话，用户机器上其它 Python 装过的包会混进便携环境，造成版本冲突/行为不一致；
#    关闭 user site 同时也避免加载 usercustomize。
#    注意：site.py 在 import 本文件之前已经把 user site 加进 sys.path 了，
#    所以除了设标志位，还必须手动把它从 sys.path 里删掉。
# ---------------------------------------------------------------------------

# this feature was added by PythonEmbed4Win.ps1
# https://github.com/jtmoon79/PythonEmbed4Win/blob/1b67a74d1289893c907b9d69a0ba4535f847c3b8/PythonEmbed4Win.ps1

# 1.1 关闭 user site 开关
# do not use user-wide site.USER_SITE path; it refers to a path location
# outside of this embed installation
site.ENABLE_USER_SITE = False

# 1.2 从 sys.path 里删除 user site 路径（原路径和 realpath 两种形式都检查）
# remove site.USER_SITE and the realpath variation from sys.path
# XXX: somewhat time consuming to do on every startup but thorough
__sys_path_index_del = []
"""index to delete from sys.path"""
__user_site_resolve = os.path.realpath(site.USER_SITE)
for __i, __path in enumerate(sys.path):
    __path_resolve = os.path.realpath(__path)
    if site.USER_SITE in (__path, __path_resolve):
        __sys_path_index_del.append(__i)
        continue
    if __user_site_resolve in (__path, __path_resolve):
        __sys_path_index_del.append(__i)
for __index_del in reversed(__sys_path_index_del):
    sys.path.pop(__index_del)
del __sys_path_index_del
del __user_site_resolve


# ---------------------------------------------------------------------------
# 2) legacy TensorRT 运行时 + PyTorch CUDA 的 DLL 搜索路径（仅 Python 3.11）
#
#    为什么要手动加：
#    legacy TensorRT 的 DLL 不在 Library\bin，
#    而是由 install/script/download_legacy_trt.py 解压到 <env>\tensorrt_runtime\<版本>\lib，
#    版本号写在 current.txt；
#    onnxruntime-gpu / TensorRT 还会借用 PyTorch 的 CUDA DLL
#    （<env>\Lib\site-packages\torch\lib）。
#    直接跑 python.exe、不激活 conda 时，
#    Windows 的 DLL 搜索路径找不到这些目录，所以这里补上。
# ---------------------------------------------------------------------------

# 保存 os.add_dll_directory() 返回的句柄：句柄一旦被 GC，对应的 DLL 搜索目录就会失效
__tensorrt_dll_directories = []
if (
    os.name == "nt"  # 仅 Windows
    and sys.version_info[:2] == (3, 11)  # 仅 3.11 推理环境需要
    and hasattr(os, "add_dll_directory")  # os.add_dll_directory 是 Windows API
):
    try:
        # 2.1 检查 <env>\tensorrt_runtime\current.txt 是否存在；不存在说明没装 legacy TRT，跳过
        __runtime_root = (
            Path(__file__).resolve().parent / "tensorrt_runtime"
        ).resolve()
        __marker_path = __runtime_root / "current.txt"
        if __marker_path.is_file():
            __runtime_version = __marker_path.read_text(encoding="utf-8").strip()
            # 2.2 校验版本号：必须是 3~4 段纯数字（防止异常内容拼进路径）
            __version_parts = __runtime_version.split(".")
            if 3 <= len(__version_parts) <= 4 and all(
                part.isdigit() for part in __version_parts
            ):
                __runtime_lib = (__runtime_root / __runtime_version / "lib").resolve()
                # 2.3 再确认 lib 目录存在，且仍在 tensorrt_runtime 之下（防路径穿越）
                if (
                    __runtime_lib.is_relative_to(__runtime_root)
                    and __runtime_lib.is_dir()
                ):
                    # 2.4 收集要加入搜索路径的目录：legacy TRT 的 lib；
                    #     如果 3.11 环境装了 torch，再把 torch/lib 也加上（共享 CUDA 依赖）
                    #     注：这里按 3.11 的布局 Lib\site-packages\torch\lib 写；
                    #         本段只在 3.11 执行，3.15 新布局 lib\python\site-packages 不适用
                    __dll_paths = [__runtime_lib]
                    __torch_lib = (
                        Path(__file__).resolve().parent
                        / "Lib"
                        / "site-packages"
                        / "torch"
                        / "lib"
                    )
                    if __torch_lib.is_dir():
                        __dll_paths.append(__torch_lib.resolve())

                    # 2.5 把缺失的目录前置到 PATH（子进程、LoadLibrary 也能找到）
                    __current_path = os.environ.get("PATH", "")
                    __path_entries = {
                        os.path.normcase(os.path.normpath(entry))
                        for entry in __current_path.split(os.pathsep)
                        if entry
                    }
                    __missing_paths = [
                        str(path)
                        for path in __dll_paths
                        if os.path.normcase(os.path.normpath(str(path)))
                        not in __path_entries
                    ]
                    if __missing_paths:
                        os.environ["PATH"] = os.pathsep.join(
                            __missing_paths
                            + ([__current_path] if __current_path else [])
                        )
                    # 2.6 加进当前进程的 DLL 搜索目录，并保存句柄防止失效
                    for __dll_path in __dll_paths:
                        __tensorrt_dll_directories.append(
                            os.add_dll_directory(str(__dll_path))
                        )
    except (OSError, ValueError):
        # 读取/权限/路径异常时静默跳过：没装 legacy TRT 的环境照常运行
        pass


# ---------------------------------------------------------------------------
# 3) 把 pip 缓存固定到当前环境内的 pip-cache/
#    不设置时 pip 默认写到 %LOCALAPPDATA%\pip\Cache（用户目录）；
#    这里改到 <env>\pip-cache，保证"删掉软件目录 = 彻底卸载"，也不污染用户目录。
#    设置的是环境变量 PIP_CACHE_DIR，对本解释器以及它启动的 pip 子进程都生效。
# ---------------------------------------------------------------------------

# redirect pip cache into the portable python folder
os.environ["PIP_CACHE_DIR"] = str(
    (Path(__file__).resolve().parent / "pip-cache").resolve()
)
