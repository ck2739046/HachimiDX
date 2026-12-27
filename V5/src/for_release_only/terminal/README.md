# 安装器的 Windows Terminal Portable

Full 与 Lite 均使用微软 [Windows Terminal 1.25.3551.0 x64 正式版](https://github.com/microsoft/terminal/releases/tag/v1.25.3551.0)。[官方 ZIP](https://github.com/microsoft/terminal/releases/download/v1.25.3551.0/Microsoft.WindowsTerminal_1.25.3551.0_x64.zip) 的 SHA-256 为 `46ec9ce3b2a5ab413bd16136302b8213fd56a2ea7d5f94a9f6a3866ff31ede52`。发布前核对完整解压内容和 WindowsTerminal.exe 的 Microsoft Corporation 签名。保留官方包内的 MIT 许可 `LICENSE`、第三方声明 `NOTICE.html` 和字体许可 `LICENSE-CASCADIA`。

## 发行文件

1. 将官方 ZIP 放在本目录。Git 忽略压缩包和整个运行目录 `V5/src/assets/terminal/`。
2. 将压缩包内 `terminal-1.25.3551.0/` 的全部内容解压到 `V5/src/assets/terminal/`，使 `WindowsTerminal.exe` 直接位于运行目录下。保留四个微软 Cascadia 字体文件，安装器不安装或注册字体。
3. 将本目录的空文件 [.portable](.portable) 和 [settings/settings.json](settings/settings.json) 按相同的相对路径复制到运行目录。不要打包运行时的 `state.json`、备份或缓存。便携配置目录需可写。升级时按[微软便携模式说明](https://learn.microsoft.com/windows/terminal/distributions)核对行为。

安装器调用 `src/assets/terminal/WindowsTerminal.exe`，使用 HachimiDX 配置，在 `src/` 启动随包 Python。无须配置默认终端。支持中文与空格路径。解压路径含英文分号时请移动整个目录。

## 显示

窗口初始为 112 × 32，12 pt，回滚历史 1500 行。字体按 `Consolas, SimHei, Segoe UI Symbol` 的顺序选择。检查英文、中文、字符画、方向键、✓ 和 ✗。缺少字体时 Windows 继续回退，目标机的字形可能有差异。

[安装器图标](../../assets/icons/main.ico) 同时用于配置图标和原生窗口图标。单标签时隐藏标签栏，保留应用修改标题的能力。[console_icon.py](../../installer/cli/console_icon.py) 通过本次 Python 的父进程和临时唯一标题定位窗口，恢复标题后按窗口 DPI 设置大小图标。保留微软原始签名，文件资源管理器中的 WindowsTerminal.exe 仍有其自带图标。

## 启动与日志

[launcher.py](../../installer/launcher.py) 为每次启动创建独立会话。[session.py](../../installer/session.py) 确认实际安装进程后等待它退出，即使终端宿主转交窗口也不会提前结束。通过 4 字节命名共享内存传递安装结果，初始为失败。

CLI 和 pip 原生 `--log` 依次写入同一份 UTF-8 草稿。[install_log.py](../../installer/install_log.py) 在安装进程结束后将有效草稿原子替换到 `data/logs/install_log.txt`。窗口大小、历史行数和菜单预览不参与日志生成。发布失败时保留旧日志和可用草稿。

升级时运行 [真实窗口测试](../../../test/test_windows_terminal.py) 和 [启动测试](../../../test/test_console_start.py)，再在中文与空格路径验证复用宿主、重复启动、Ctrl+C、提前关窗、pip 进度与日志。
