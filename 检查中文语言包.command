#!/bin/bash
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SCRIPT_PATH="$SCRIPT_DIR/LanguagePack.mac.py"
PYTHON_BIN="/usr/bin/python3"
USER_HOME="$HOME"

pause_if_interactive() {
  if [ -t 0 ]; then
    read -r -p "按回车键关闭窗口..."
  fi
}

if [ ! -f "$SCRIPT_PATH" ]; then
  echo "找不到健康检查脚本：$SCRIPT_PATH"
  pause_if_interactive
  exit 1
fi

if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="$(command -v python3 || true)"
fi

if [ -z "${PYTHON_BIN:-}" ]; then
  echo "找不到 Python 3。请先安装或启用系统 Python 3。"
  pause_if_interactive
  exit 1
fi

cd "$SCRIPT_DIR" || exit 1
"$PYTHON_BIN" "$SCRIPT_PATH" --check --user-home "$USER_HOME"
STATUS=$?
if [ $STATUS -ne 0 ]; then
  echo
  echo "健康检查未通过，请根据上方错误处理。"
fi
pause_if_interactive
exit $STATUS
