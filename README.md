# MaaWuwa WSL2 分享版

本项目用于 Windows x64 上的同机 WSL2 模式。鸣潮在 Windows 中运行。Windows 端的 `bin/MaaWuwaBridge.exe` 负责截图和键鼠桥接，界面、图像识别和任务逻辑在 Ubuntu 中运行。

安装前请从 [Releases](https://github.com/venusmariga/MaaWuwa-WSL2/releases/latest) 下载 MaaWuwa-WSL2-x64.zip。发布包包含编译好的 Windows 桥接程序。

## 首次安装

1. 在装有 WSLg 的 Windows 11 或 Windows 10 19044 及以上版本使用 Ubuntu 22.04。管理员 PowerShell 可使用 `wsl --install -d Ubuntu-22.04` 安装。按提示重启后，从开始菜单打开一次 Ubuntu 并创建 Linux 用户，用 `wsl --list --verbose` 确认发行版为 `Ubuntu-22.04`、版本为 `2`。[安装 WSL](https://learn.microsoft.com/windows/wsl/install) · [WSLg 要求](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps)
2. 在 Ubuntu 中按文档安装 `uv`。第一次配置需要联网下载 Python 3.12 和 Linux 依赖。[uv 安装说明](https://docs.astral.sh/uv/getting-started/installation/)
3. 把整个压缩包解压到有写入权限的 Windows 目录，双击 `安装 MaaWuwa WSL2.bat`。安装器把虚拟环境放在 Ubuntu 用户目录的 `~/.local/share/maawuwa-wsl/venv`，并自动执行项目自检。
4. 在 Windows 打开鸣潮并进入游戏，再双击 `启动 MaaWuwa WSL2.bat`。游戏客户区使用 16:9，至少 1280×720。到 MaaWuwa 界面选择任务即可。

## 界面打不开时

- 若 Ubuntu 已存在但没有图形环境，使用 `wsl --update` 更新 WSL，重启 WSL 后再打开界面。[WSLg 排查说明](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps#troubleshooting)
- 若 Qt 报 `xcb` 或共享库缺失，在 Ubuntu 22.04 中安装缺少的图形运行库。中文字体也可通过 `fonts-noto-cjk` 安装。

```bash
sudo apt update
sudo apt install libgl1 libegl1 libglib2.0-0 libdbus-1-3 \
  libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 \
  libxcb-render-util0 libxcb-xinerama0 fonts-noto-cjk
```

## 包内文件

- `main.py`、`config.py`、`maawuwa/`、`ok/`、`src/` 是项目入口和源码。
- `assets/`、`resource/`、`icons/`、`i18n/` 是识别模板、模型、界面图标和翻译。
- `bin/MaaWuwaBridge.exe` 已编译。Windows 上运行分享版只需这个桥接程序，安装步骤只会在 WSL 内配置 Python。
- `native/wsl_bridge/` 和 `tools/build_wsl_bridge.ps1` 提供桥接源码和构建脚本。`LICENSE.txt` 与 `ok/LICENSE.txt` 随包提供。
- 首次使用时程序会生成 `configs/` 和 `logs/`。分享包使用默认设置。

## 从源码构建

在 Windows 上安装 Visual Studio 2022 C++ 桌面开发工具、Windows SDK 10.0.22621 或更新版本及 CMake 3.24 或更新版本。运行以下 PowerShell 命令生成桥接程序，再使用上面的安装和启动脚本。

    .\tools\build_wsl_bridge.ps1

本项目以 coco-ww 为迁移基础，使用 [MaaFramework](https://github.com/MaaXYZ/MaaFramework)，部分任务流程沿用 [ok-wuthering-waves](https://github.com/ok-oldking/ok-wuthering-waves)。
