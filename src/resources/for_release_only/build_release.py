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


def main():

    # 构建前校验一下 version.json
    version_check_result = AppInfoManage.load(PathManage.VERSION_JSON_PATH)
    if not version_check_result.is_ok:
        print(f"\nversion.json validation failed:\n{version_check_result.error_msg}\n")
        sys.exit(1)

    for variant in VARIANTS:
        set_variant(variant)
        build_release()

    print("\nAll release builds completed.\n")


# 每次运行会构建出这两个版本
# fmt: off
VARIANTS = (
    {"dir_name": "HachimiDX", "is_lite": False},
    {"dir_name": "HachimiDX-Lite", "is_lite": True},
)
# fmt: on

# 由 set_variant() 设置
RELEASE_DIR = None
IS_LITE = None


def set_variant(variant: dict) -> None:
    global RELEASE_DIR, IS_LITE
    RELEASE_DIR = PathManage.ROOT_DIR / variant["dir_name"]
    IS_LITE = variant["is_lite"]


def build_release() -> None:

    print(f"\nBuilding {RELEASE_DIR.name}...\n")

    if RELEASE_DIR.is_dir():
        shutil.rmtree(RELEASE_DIR)
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)

    # 将 src 目录下所有 .py 文件复制到 release 目录
    for src_file in (PathManage.ROOT_DIR / "src").rglob("*.py"):
        if "for_release_only" in src_file.parts:
            continue  # 过滤
        relative_path = src_file.relative_to(PathManage.ROOT_DIR)
        dest_file = RELEASE_DIR / relative_path
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        dest_file.write_bytes(src_file.read_bytes())

    write_version_json()
    copy_app_resources()
    copy_root()
    print(f"\n{RELEASE_DIR.name} build completed.")


def write_version_json() -> None:
    """把仓库的 src/version.json 复制到发布目录，并写入当前版本的 edition"""
    data = json.loads(PathManage.VERSION_JSON_PATH.read_text(encoding="utf-8"))
    data["edition"] = "lite" if IS_LITE else "full"

    target = RELEASE_DIR / "src" / "version.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="",
    )


def copy_app_resources():

    # locales folder
    copy_to_release(PathManage.LOCALES_DIR)
    # doc folder
    copy_to_release(PathManage.RESOURCES_DIR / "doc")
    # icon
    copy_to_release(PathManage.APP_ICON_PATH)
    # click template
    copy_to_release(PathManage.CLICK_TEMPLATE_PATH)
    # test videos
    copy_to_release(PathManage.TEST_H264_PATH)

    # 解压 models
    # Lite 版无模型，只建空目录以通过 PathManage 校验
    models_target_dir = RELEASE_DIR / "data" / "models"
    if IS_LITE:
        models_target_dir.mkdir(parents=True, exist_ok=True)
    else:
        models_dir = FOR_RELEASE_ONLY_DIR / "models"
        for model_zip in models_dir.glob("*.zip"):
            extract_with_bandizip(model_zip, models_target_dir, mode="file")

    # 解压 python 到目录
    python_path = FOR_RELEASE_ONLY_DIR / "python_portable" / "python.zip"
    python_target_path = RELEASE_DIR / "python"
    extract_with_bandizip(python_path, python_target_path, mode="dir")
    # 复制 sitecustomize.py 到 python 目录
    sitecustomize_path = FOR_RELEASE_ONLY_DIR / "python_portable" / "sitecustomize.py"
    copy_to_release(sitecustomize_path, python_target_path / "sitecustomize.py")
    # 复制 pip.ini 到 python 目录
    pip_ini_path = FOR_RELEASE_ONLY_DIR / "python_portable" / "pip.ini"
    copy_to_release(pip_ini_path, python_target_path / "pip.ini")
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

    # 解压 ffmpeg 到目录
    ffmpeg_path = FOR_RELEASE_ONLY_DIR / "ffmpeg-8.0.1-essentials_build.7z"
    ffmpeg_target_path = RELEASE_DIR / "src" / "resources" / "ffmpeg"
    extract_with_bandizip(ffmpeg_path, ffmpeg_target_path, mode="dir")

    # 复制 majdata
    majdata_dir = FOR_RELEASE_ONLY_DIR / "majdatax"
    majdata_target_path = RELEASE_DIR / "src" / "resources" / "majdatax"
    copy_to_release(majdata_dir, majdata_target_path)

    # 复制 BPM-Measurer
    bpm_measurer_dir = FOR_RELEASE_ONLY_DIR / "BPM-Measurer"
    bpm_measurer_target_path = RELEASE_DIR / "src" / "resources" / "BPM-Measurer"
    copy_to_release(bpm_measurer_dir, bpm_measurer_target_path)

    # 复制 launcher
    launcher = FOR_RELEASE_ONLY_DIR / "launcher" / "HachimiDX.exe"
    copy_to_release(launcher, RELEASE_DIR / "HachimiDX.exe")


def copy_root():

    # /install
    copy_to_release(PathManage.ROOT_DIR / "install")

    # license
    copy_to_release(PathManage.ROOT_DIR / "LICENSE")
    # readme
    copy_readme()


# readme 在 release 里位于 src/resources/doc/
# 链接里的 `src/resources/` 前缀要改成相对 doc 的 `../`
README_LINK_PATTERNS = (
    (r"(?<=\]\()src/resources/", "../"),
    (r'(?<=src=")src/resources/', "../"),
)


def copy_readme():
    doc_dir = RELEASE_DIR / "src" / "resources" / "doc"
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


def copy_to_release(input_path: Path, target_path: Path | None = None):

    if input_path.is_dir():
        # 先删除文件夹内的 __pychache___
        for pycache in input_path.rglob("__pycache__"):
            if pycache.is_dir():
                shutil.rmtree(pycache)

        if target_path is None:
            # 用 root 下的相对路径构建目标路径
            relative_path = input_path.relative_to(PathManage.ROOT_DIR)
            dest_dir = RELEASE_DIR / relative_path
        else:
            dest_dir = target_path
        # 在 release 目录下创建相同的目录结构
        dest_dir.mkdir(parents=True, exist_ok=True)
        # 复制
        shutil.copytree(str(input_path), str(dest_dir), dirs_exist_ok=True)

    elif input_path.is_file():
        if target_path is None:
            # 用 root 下的相对路径构建目标路径
            relative_path = input_path.relative_to(PathManage.ROOT_DIR)
            dest_file = RELEASE_DIR / relative_path
        else:
            dest_file = target_path
        # 在 release 目录下创建相同的目录结构
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        # 复制
        dest_file.write_bytes(input_path.read_bytes())

    else:
        print(f"copy_to_release: Warning: {input_path} is not a file or dir, skipping.")


def upgrade_pip(python_exe: Path):
    # 与 install/script/main.py 的 PYPI_MIRRORS 保持一致, 前者失败时回退到下一个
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
