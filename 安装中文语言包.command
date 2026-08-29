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
  echo "找不到安装器核心脚本：$SCRIPT_PATH"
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
echo "准备安装 Claude 中文语言包，需要输入 macOS 登录密码。"
if ! sudo -v; then
  echo "未获得管理员权限，安装已取消。"
  pause_if_interactive
  exit 1
fi

sudo "$PYTHON_BIN" "$SCRIPT_PATH" --user-home "$USER_HOME" --launch
STATUS=$?
if [ $STATUS -ne 0 ]; then
  echo
  echo "安装失败，原始 Claude.app 未被替换或已自动回滚。"
else
  echo
  echo "安装与启动预检均已通过。"
fi
pause_if_interactive
exit $STATUS
