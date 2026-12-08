#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."

if [[ "$(uname -m)" != x86_64 ]]; then
    printf '此分享包需要 x64 Windows 和 x86_64 WSL2。\n' >&2
    exit 1
fi

if command -v uv >/dev/null 2>&1; then
    uv_cmd=uv
elif [[ -x "$HOME/.local/bin/uv" ]]; then
    uv_cmd="$HOME/.local/bin/uv"
else
    printf '请先在 Ubuntu 中安装 uv，然后重新运行安装程序。参见 https://docs.astral.sh/uv/getting-started/installation/\n' >&2
    exit 1
fi

venv_dir="${MAAWUWA_WSL_VENV_DIR:-$HOME/.local/share/maawuwa-wsl/venv}"
if [[ ! -x "$venv_dir/bin/python" ]]; then
    mkdir -p -- "$(dirname -- "$venv_dir")"
    "$uv_cmd" venv --python 3.12 "$venv_dir"
fi
"$uv_cmd" pip install --python "$venv_dir/bin/python" -r requirements.txt
QT_QPA_PLATFORM=offscreen "$venv_dir/bin/python" main.py --check
printf '安装完成。请双击「启动 MaaWuwa WSL2.bat」。\n'
