import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).parents[3].resolve()
if root not in sys.path:
    sys.path.insert(0, str(root))

from src.services import AppInfoManage, PathManage

FOR_RELEASE_ONLY_DIR = PathManage.RESOURCES_DIR / "for_release_only"

FULL_DIR = PathManage.ROOT_DIR / "HachimiDX"
LITE_DIR = PathManage.ROOT_DIR / "HachimiDX-Lite"


def main():

    # 构建前确认 Bandizip 可用
    if shutil.which("bandizip") is None:
        print(
            "\n未检测到 Bandizip。请先安装 Bandizip，"
            "并确保 bandizip 命令已加入 PATH。\n"
        )
        sys.exit(1)

    # 构建前校验 version.json
    version_check_result = AppInfoManage.load(PathManage.VERSION_JSON_PATH)
    if not version_check_result.is_ok:
        print(f"\nversion.json validation failed:\n{version_check_result.error_msg}\n")
        sys.exit(1)

    build_full_release()
    print("\n================")
    build_lite_release()

    print("\n================")
    print("\nAll release builds completed.\n")


def build_full_release() -> None:
    print(f"\nBuilding {FULL_DIR.name}...\n")

    if FULL_DIR.is_dir():
        shutil.rmtree(FULL_DIR)
    FULL_DIR.mkdir(parents=True, exist_ok=True)

    copy_src_py_files(FULL_DIR)
    write_version_json(FULL_DIR, "full")
    copy_app_resources(FULL_DIR)
    extract_python(FULL_DIR)
    copy_root(FULL_DIR)

    copy_models(FULL_DIR)  # full 版需要模型

    print(f"\n{FULL_DIR.name} build completed.")


def build_lite_release() -> None:
    print(f"\nBuilding {LITE_DIR.name}...\n")

    if LITE_DIR.is_dir():
        shutil.rmtree(LITE_DIR)
    LITE_DIR.mkdir(parents=True, exist_ok=True)

    copy_src_py_files(LITE_DIR)
    write_version_json(LITE_DIR, "lite")
    copy_app_resources(LITE_DIR)
    extract_python(LITE_DIR)
    copy_root(LITE_DIR)

    print(f"\n{LITE_DIR.name} build completed.")


def copy_src_py_files(release_dir: Path) -> None:

    for src_file in (PathManage.ROOT_DIR / "src").rglob("*.py"):
        if "for_release_only" in src_file.parts:
            continue  # 过滤 for_release_only 目录
        relative_path = src_file.relative_to(PathManage.ROOT_DIR)
        dest_file = release_dir / relative_path
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        dest_file.write_bytes(src_file.read_bytes())


def write_version_json(release_dir: Path, edition: str) -> None:
    # 读取原始 version.json 并更新 edition 字段
    data = json.loads(PathManage.VERSION_JSON_PATH.read_text(encoding="utf-8"))
    data["edition"] = edition
    # 写入 release
    target = release_dir / "src" / "version.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="",
    )


def copy_app_resources(release_dir: Path) -> None:

    # locales folder
    copy_to_release(release_dir, PathManage.LOCALES_DIR)
    # doc folder
    copy_to_release(release_dir, PathManage.RESOURCES_DIR / "doc")
    # icon
    copy_to_release(release_dir, PathManage.APP_ICON_PATH)
    copy_to_release(release_dir, PathManage.MAJDATAX_ICON_PATH)
    # click template
    copy_to_release(release_dir, PathManage.CLICK_TEMPLATE_PATH)
    # test videos
    copy_to_release(release_dir, PathManage.TEST_H264_PATH)

    # 解压 ffmpeg 到目录
    ffmpeg_path = FOR_RELEASE_ONLY_DIR / "ffmpeg-8.0.1-essentials_build.7z"
    ffmpeg_target_path = release_dir / "src" / "resources" / "ffmpeg"
    extract_with_bandizip(ffmpeg_path, ffmpeg_target_path, mode="dir")

    # 复制 majdata
    for majdata_dir_name in ("MajdataView", "MajdataEdit"):
        majdata_target_path = release_dir / "src" / "resources" / majdata_dir_name
        copy_to_release(
            release_dir,
            FOR_RELEASE_ONLY_DIR / majdata_dir_name,
            majdata_target_path,
        )

    # 复制 BPM-Measurer
    bpm_measurer_dir = FOR_RELEASE_ONLY_DIR / "BPM-Measurer"
    bpm_measurer_target_path = release_dir / "src" / "resources" / "BPM-Measurer"
    copy_to_release(release_dir, bpm_measurer_dir, bpm_measurer_target_path)

    # 复制 launcher
    launcher = FOR_RELEASE_ONLY_DIR / "launcher" / "HachimiDX.exe"
    copy_to_release(release_dir, launcher, release_dir / "HachimiDX.exe")


def extract_python(release_dir: Path) -> None:

    #  解压 portable python
    python_path = FOR_RELEASE_ONLY_DIR / "python_portable" / "python.zip"
    python_target_path = release_dir / "python"
    extract_with_bandizip(python_path, python_target_path, mode="dir")
    # 复制 sitecustomize.py 到 python
    sitecustomize_path = FOR_RELEASE_ONLY_DIR / "python_portable" / "sitecustomize.py"
    copy_to_release(
        release_dir, sitecustomize_path, python_target_path / "sitecustomize.py"
    )
    # 复制 pip.ini 到 python
    pip_ini_path = FOR_RELEASE_ONLY_DIR / "python_portable" / "pip.ini"
    copy_to_release(release_dir, pip_ini_path, python_target_path / "pip.ini")
    # 更新 pip & wheel
    python_exe = python_target_path / "python.exe"
    upgrade_pip(python_exe)
    # 删除 pip 缓存
    pip_cache_dir = python_target_path / "pip-cache"
    if pip_cache_dir.is_dir():
        shutil.rmtree(pip_cache_dir)
    # 删除 pycache
    pycache_dir = python_target_path / "__pycache__"
    if pycache_dir.is_dir():
        shutil.rmtree(pycache_dir)


def copy_models(release_dir: Path) -> None:
    (release_dir / "data").mkdir(parents=True, exist_ok=True)
    models_target_dir = release_dir / "data" / "models"
    models_target_dir.mkdir(parents=True, exist_ok=True)
    models_dir = FOR_RELEASE_ONLY_DIR / "models"
    for model_zip in models_dir.glob("*.zip"):
        extract_with_bandizip(model_zip, models_target_dir, mode="file")


def copy_root(release_dir: Path) -> None:
    # /install
    copy_to_release(release_dir, PathManage.ROOT_DIR / "install")
    # license
    copy_to_release(release_dir, PathManage.ROOT_DIR / "LICENSE")
    # readme
    copy_readme(release_dir)


# readme 在 release 里位于 src/resources/doc/
# 链接里的 `src/resources/` 前缀要改成相对 doc 的 `../`
README_LINK_PATTERNS = (
    (r"(?<=\]\()src/resources/", "../"),
    (r'(?<=src=")src/resources/', "../"),
)


def copy_readme(release_dir: Path) -> None:
    doc_dir = release_dir / "src" / "resources" / "doc"
    doc_dir.mkdir(parents=True, exist_ok=True)
    for file_name in ("README.md", "README_zh_cn.md"):
        text = (PathManage.ROOT_DIR / file_name).read_text(encoding="utf-8")
        for pattern, replacement in README_LINK_PATTERNS:
            text = re.sub(pattern, replacement, text)
        (doc_dir / file_name).write_text(text, encoding="utf-8", newline="")


def extract_with_bandizip(archive_path: Path, extract_path: Path, mode: str):
    """需要预先安装 bandizip 且在 PATH 中可用"""

    # Bandizip 智能解压到此处
    if mode == "dir":
        # 因为会在目标文件夹内新建一个压缩包同名文件夹，所以解压地址要使用 extract_path.parent
        cmd = [
            "bandizip",
            "bx",
            f"-o:{extract_path.parent}",
            "-target:auto",
            str(archive_path),
        ]
        result = subprocess.run(cmd, capture_output=True, check=False, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"Bandizip 解压失败: {result.stderr}")
        # 智能解压会剥掉唯一的顶层同名文件夹
        # 解压结果可能就是 extract_path, 仅在需要时才重命名
        real_extracted_dir = extract_path.parent / archive_path.stem
        if (
            real_extracted_dir.is_dir()
            and real_extracted_dir.resolve() != extract_path.resolve()
        ):
            os.rename(real_extracted_dir, extract_path)
    elif mode == "file":
        # 解压到目标路径时不创建压缩包同名文件夹
        cmd = ["bandizip", "x", f"-o:{extract_path}", str(archive_path)]
        result = subprocess.run(cmd, capture_output=True, check=False, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"Bandizip 解压失败: {result.stderr}")
    else:
        print(f"extract_with_bandizip: Invalid mode: {mode}")


def copy_to_release(
    release_dir: Path, input_path: Path, target_path: Path | None = None
) -> None:

    if input_path.is_dir():
        if target_path is None:
            # 用 root 下的相对路径构建目标路径
            relative_path = input_path.relative_to(PathManage.ROOT_DIR)
            dest_dir = release_dir / relative_path
        else:
            dest_dir = target_path
        # 在 release 目录下创建相同的目录结构
        dest_dir.mkdir(parents=True, exist_ok=True)
        # 复制时跳过 pycache
        shutil.copytree(
            str(input_path),
            str(dest_dir),
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )

    elif input_path.is_file():
        if target_path is None:
            # 用 root 下的相对路径构建目标路径
            relative_path = input_path.relative_to(PathManage.ROOT_DIR)
            dest_file = release_dir / relative_path
        else:
            dest_file = target_path
        # 在 release 目录下创建相同的目录结构
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        # 复制
        dest_file.write_bytes(input_path.read_bytes())

    else:
        print(f"copy_to_release: Warning: {input_path} is not a file or dir, skipping.")


def upgrade_pip(python_exe: Path):
    # 与 install 的 PYPI_MIRRORS 保持一致, 前者失败时回退到下一个
    PIP_MIRRORS = (
        ("Tsinghua Uni", "https://pypi.tuna.tsinghua.edu.cn/simple"),
        ("Tencent Cloud", "https://mirrors.cloud.tencent.com/pypi/simple"),
        ("Huawei Cloud", "https://repo.huaweicloud.com/repository/pypi/simple"),
        ("Alibaba Cloud", "https://mirrors.aliyun.com/pypi/simple"),
        ("Official", "https://pypi.org/simple"),
    )
    for name, index in PIP_MIRRORS:
        print(f"update pip & wheel (mirror: {name})")
        # fmt: off
        result = subprocess.run(
            [
                str(python_exe), "-m", "pip", "install",
                "--upgrade", "pip", "wheel",
                "--no-warn-script-location",
                "-i", index,
            ],
            check=False,
        )
        # fmt: on
        if result.returncode == 0:
            return
        print(f"mirror「{name}」installation failed, switching to the next mirror...")
    raise RuntimeError("All pypi mirrors failed to update pip & wheel")


if __name__ == "__main__":
    main()
