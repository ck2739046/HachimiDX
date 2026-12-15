环境创建于 2026.12.15, 使用 python 3.11.18 + 3.15.3

https://archive.docs.nvidia.com/tensorrt/tensorrt-861/release-notes/index.html

为了兼容 gtx1000 系显卡, tensorRT 8.6.1 最高仅支持到 py 3.11


## 1. 下载 micromamba 本体

https://github.com/mamba-org/micromamba-releases/releases/latest

下载 `micromamba-win-64.exe` 放到项目根目录


## 2. 创建 python 环境

> ***在项目根目录 打开终端 运行指令***

2.1 下载主环境：Python 3.15 → `python/`

```powershell
.\micromamba-win-64.exe create -y --prefix "$PWD\python" --root-prefix "$PWD\.mamba" --override-channels --channel https://mirrors.ustc.edu.cn/anaconda/cloud/conda-forge python=3.15
```

2.2 下载推理环境：Python 3.11 → `python311/`

```powershell
.\micromamba-win-64.exe create -y --prefix "$PWD\python311" --root-prefix "$PWD\.mamba" --override-channels --channel https://mirrors.ustc.edu.cn/anaconda/cloud/conda-forge python=3.11
```

解释:
- `--prefix`: 指定该 Python 环境的绝对安装路径，两个版本要给两个不同的路径
- `--root-prefix`: 指令 micromamba 自身的根目录 (放下载缓存、metadata 等)，两个环境共用一个即可
- `--override-channels`: 禁用所有默认 channel, 只走镜像源
- `--channel`: 指定镜像源
- `python=3.x`: 指定安装的 python 大版本


## 3. 后处理

运行完毕后, 根目录应该会出现 `.mamba/`、`python/`、`python311/` 三个文件夹：

```text
ROOT/
├─ .mamba/ 
├─ python/
└─ python311/
└─ micromamba-win-64.exe
```

- 删除 `.mamba/` 文件夹和 `micromamba-win-64.exe` 本体。

```powershell
Remove-Item -LiteralPath '.mamba' -Recurse -Force; Remove-Item -LiteralPath 'micromamba-win-64.exe' -Force
```

- 删除两个 python 里的 `conda-meta/` 文件夹。

```powershell
foreach ($env in 'python', 'python311') { Remove-Item -LiteralPath "$env\conda-meta" -Recurse -Force }
```

- 删除两个 python 里的 `*.pdb`, `*.pyc`, `__pycache__/` 无用文件。

```powershell
foreach ($env in 'python', 'python311') { Get-ChildItem -LiteralPath $env -Recurse -Force -File | Where-Object { $_.Extension -in '.pdb', '.pyc' } | Remove-Item -Force; Get-ChildItem -LiteralPath $env -Recurse -Force -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force }
```

- 将本文档同位置的 `sitecustomize.py` 和 `pip.ini` 分别放入两个 python 文件夹内。
