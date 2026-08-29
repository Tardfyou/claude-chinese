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
  echo "找不到卸载器核心脚本：$SCRIPT_PATH"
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
echo "准备卸载中文包并恢复官方 Claude，需要输入 macOS 登录密码。"
if ! sudo -v; then
  echo "未获得管理员权限，卸载已取消。"
  pause_if_interactive
  exit 1
fi

sudo "$PYTHON_BIN" "$SCRIPT_PATH" --uninstall --user-home "$USER_HOME" --launch
STATUS=$?
if [ $STATUS -ne 0 ]; then
  echo
  echo "卸载失败；脚本已尽可能保留或回滚当前 Claude.app。"
else
  echo
  echo "官方 Claude 已恢复，中文包托管文件已清理。"
fi
pause_if_interactive
exit $STATUS
