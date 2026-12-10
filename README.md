<img src="https://huiji-public.huijistatic.com/wuwa/uploads/a/aa/%E9%B8%A3%E6%BD%AE_%E9%A3%9E%E8%A1%8C%E9%9B%AA%E7%BB%92.gif" alt="飞行雪绒" width="112">

# MaaWuwa WSL2 分享版

MaaWuwa 是《鸣潮》桌面辅助工具，支持自动战斗、刷 4C 声骸、日常任务、批量强化声骸，以及深塔、矩阵和海墟的自动编队和挑战。[更新日志](CHANGELOG.md)

本项目将 coco-ww 的队伍轴与战斗逻辑迁移到 MaaFramework，日常和声骸相关流程参考 ok-wuthering-waves，中文识别使用 MaaCommonAssets 提供的 OCR 模型。[coco-ww](https://github.com/wk321425/coco-ww) · [ok-wuthering-waves](https://github.com/ok-oldking/ok-wuthering-waves) · [MaaFramework](https://github.com/MaaXYZ/MaaFramework) · [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets)

从 [GitHub Releases](https://github.com/venusmariga/MaaWuwa-WSL2/releases/latest) 下载 `MaaWuwa-WSL2-x64.zip`。发布包包含编译好的 Windows 桥接程序。

## 首次安装

1. 在装有 WSLg 的 Windows 11 或 Windows 10 19044 及以上版本使用 Ubuntu 22.04。管理员 PowerShell 可使用 `wsl --install -d Ubuntu-22.04` 安装。按提示重启后，从开始菜单打开一次 Ubuntu 并创建 Linux 用户，用 `wsl --list --verbose` 确认发行版为 `Ubuntu-22.04`、版本为 `2`。[安装 WSL](https://learn.microsoft.com/windows/wsl/install) · [WSLg 要求](https://learn.microsoft.com/windows/wsl/tutorials/gui-apps)
2. 在 Ubuntu 中按文档安装 `uv`。第一次配置需要联网下载 Python 3.12 和 Linux 依赖。[uv 安装说明](https://docs.astral.sh/uv/getting-started/installation/)
3. 把整个压缩包解压到有写入权限的 Windows 目录，双击 `安装 MaaWuwa WSL2.bat`。安装器把虚拟环境放在 Ubuntu 用户目录的 `~/.local/share/maawuwa-wsl/venv`，并自动执行项目自检。
4. 双击 `启动 MaaWuwa WSL2.bat`。标题栏显示桥接启动状态。打开鸣潮并进入游戏后，在 MaaWuwa 点击「启动」或选择任务。游戏客户区使用 16:9，至少 1280×720。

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

## 自动打本

在「自动打本」勾选拥有的角色并填写共鸣链，三个副本共用这份角色库。切换深塔、矩阵或海墟，查看推荐配队、调整关卡选项，并按需刷新工坊索引和下载队伍轴。自动打本期间选中的队伍轴临时生效，下载的轴保存在队伍存档中。

各副本支持「只编队不开打」。熟悉设置后，可在首页右侧更换快捷任务，直接启动逆境深塔、终焉矩阵或冥歌海墟。
遇到冥歌海墟换期弹出的「上期回顾」时，先在游戏内处理记录复写，再启动海墟任务。

## 日常与声骸任务

- **每日任务** 在「日常活动」中配置。可选择无音区、凝素领域或模拟领域消耗体力，并领取日常、邮件和先约电台奖励。按需启用梦魇巢穴、开声骸箱或接续刷 4C。
- **噩梦巢穴任务** 可选择梦魇祓除、残象聚落或两者，按索拉指南中的进度寻找待处理的巢穴。
- **无音区** 在任务设置中填写目标在索拉指南无音清剿名单里的序号，从 1 开始。独立运行时会刷取并领取奖励，直到可用体力不足。
- **批量强化声骸** 在「声骸管理」中启动。使用简体或繁体中文游戏界面，先在背包中筛选要强化的声骸，并按等级从低到高排序。游戏的强化设置需打开「阶段放入」和「强化并调谐」。任务会耗用强化和调谐材料，锁定符合条件的声骸，并标记不符合条件的声骸为弃置。强化结果截图保存到 `screenshots/echo-enhance/`。

## 从源码构建

在 Windows 上安装 Visual Studio 2022 C++ 桌面开发工具、Windows SDK 10.0.22621 或更新版本及 CMake 3.24 或更新版本。运行以下 PowerShell 命令生成桥接程序，再使用上面的安装和启动脚本。

    .\tools\build_wsl_bridge.ps1

## 来源

- 页首飞行雪绒动图来源。[鸣潮百科](https://wuwa.huijiwiki.com/wiki/%E6%96%87%E4%BB%B6%3A%E9%B8%A3%E6%BD%AE_%E9%A3%9E%E8%A1%8C%E9%9B%AA%E7%BB%92.gif)
- 游戏代码和资源来自 coco-ww，已同步到 [v2.0.0 对应提交](https://github.com/wk321425/coco-ww/commit/ee01fa14759ed171a7e8bcd288cfd83b9e6a35ce)，保留[原项目许可证](LICENSE.txt)和[兼容代码许可证](ok/LICENSE.txt)。
- 每日任务、噩梦巢穴、无音区、批量强化声骸及相关模板和翻译来自 [ok-wuthering-waves](https://github.com/ok-oldking/ok-wuthering-waves) 的 `d7f4bc3b`。
- Maa OCR 模型来自 [MaaCommonAssets 的 PP-OCRv5 中文模型目录](https://github.com/MaaXYZ/MaaCommonAssets/tree/dabcd4681ac990dc4361de26416d986abd80e4aa/OCR/ppocr_v5/zh_cn)，并附带[模型来源说明](resource/model/ocr/README.md)。
- 框架版本和接口参考 [MaaFramework v6.0.0](https://github.com/MaaXYZ/MaaFramework/tree/v6.0.0)。
