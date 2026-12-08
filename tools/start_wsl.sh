#!/usr/bin/env bash

venv_dir="${MAAWUWA_WSL_VENV_DIR:-$HOME/.local/share/maawuwa-wsl/venv}"
python="$venv_dir/bin/python"
if [[ ! -x "$python" ]]; then
    printf '找不到 WSL 版 MaaWuwa 的 Python 环境：%s\n请先双击「安装 MaaWuwa WSL2.bat」，或在 WSL 中运行 bash tools/setup_wsl.sh。\n' "$python" >&2
    exit 1
fi

exec "$python" main.py "$@"
