"""Build the WSL2 distribution from an explicit set of project files."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = 'MaaWuwa-WSL2-x64'
RUNTIME_DIRS = ('maawuwa', 'ok', 'src', 'assets', 'resource', 'icons', 'i18n')
ROOT_FILES = ('main.py', 'config.py', 'requirements.txt', 'LICENSE.txt',
              '安装 MaaWuwa WSL2.bat', '启动 MaaWuwa WSL2.bat')
TOOLS = ('tools/start_wsl.sh', 'tools/setup_wsl.sh', 'tools/build_wsl_bridge.ps1')
IGNORED_SUFFIXES = {'.pyc', '.pyo', '.bak', '.tmp', '.log'}


def main():
    bridge = ROOT / 'bin/MaaWuwaBridge.exe'
    if not bridge.is_file():
        raise SystemExit('请先运行 tools/build_wsl_bridge.ps1，生成 Windows 桥接 EXE。')

    files = [ROOT / path for path in (*ROOT_FILES, *TOOLS)]
    files.append(bridge)
    for directory in RUNTIME_DIRS:
        for path in (ROOT / directory).rglob('*'):
            if (path.is_file() and path.suffix not in IGNORED_SUFFIXES
                    and not any(part.startswith('.') or part == '__pycache__'
                                for part in path.relative_to(ROOT).parts)):
                files.append(path)
    native = ROOT / 'native/wsl_bridge'
    files.extend(path for path in native.iterdir()
                 if path.name == 'CMakeLists.txt' or path.suffix in {'.cpp', '.h'})

    output = ROOT / 'dist' / f'{PACKAGE}.zip'
    output.parent.mkdir(exist_ok=True)
    temporary = output.with_suffix('.zip.tmp')
    with ZipFile(temporary, 'w', compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(files):
            archive.write(path, f'{PACKAGE}/{path.relative_to(ROOT).as_posix()}')
        archive.write(ROOT / 'docs/WSL2分享版.md', f'{PACKAGE}/README.md')
    temporary.replace(output)
    print(output)


if __name__ == '__main__':
    main()
