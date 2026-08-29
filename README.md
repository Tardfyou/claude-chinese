# Claude Desktop 简体中文增强包

为 macOS Claude Desktop 安装版本兼容的简体中文资源，提供一键安装、一键卸载和健康检查。

本项目基于 LifeActor、Pheo Hu 与 RICK 的中文语言包继续维护，重点解决新版 Claude 的翻译错位、Python 3.9 安装报错、Workspace 启动失败、关键权限丢失和卸载残留问题。

> 非 Anthropic 官方项目。修改 Claude.app 会使外层官方签名失效；安装器只对外层应用执行本机临时签名，并保留关键嵌套组件的 Anthropic 官方签名。

## 当前状态

- 已验证 Claude Desktop：`1.40609.0`
- desktop-shell：`605/605`，当前目录全覆盖
- ion-dist：安装时安全匹配 `15,908/23,738`；未匹配项回退为官方英文
- Python：兼容 macOS 自带 Python `3.9`
- 核心能力：Workspace/Cowork 虚拟化、麦克风、摄像头等权限保留

中英混合是有意的安全策略。Claude 更新后，只有英文原文仍然一致的译文才会安装，避免把旧 key 的中文错误套到新含义上。

## macOS 一键使用

### 安装

1. 从本仓库下载 ZIP 并解压，或执行 `git clone https://github.com/Tardfyou/claude-chinese.git`。
2. 双击 `安装中文语言包.command`。
3. 输入 macOS 登录密码。脚本会自动退出 Claude、制作补丁、验证签名与隔离启动、保存官方备份、替换应用并重新启动。

如果 Finder 提示脚本没有执行权限，在项目目录运行一次：

```bash
chmod +x ./安装中文语言包.command ./卸载中文语言包.command ./检查中文语言包.command
```

### 健康检查

双击 `检查中文语言包.command`。检查内容包括：

- 应用完整性与深度签名
- Workspace、麦克风、摄像头权限
- 关键嵌套组件的 Anthropic Team ID
- 官方完整备份
- zh-CN 资源与语言白名单
- 使用独立临时配置的真实启动预检

### 卸载

双击 `卸载中文语言包.command`。脚本会恢复安装前的官方 Claude.app、切回英文配置，并清理本项目的托管备份目录。

## 为什么新版安装器更稳

安装过程采用“先验证、后替换”：

1. 将 Claude.app 复制到隔离临时目录。
2. 根据当前英文原文筛选兼容译文。
3. 只修改资源和语言白名单。
4. 只重签最外层 Claude.app。
5. 验证深度签名、权限、关键嵌套 Team ID 和中文资源。
6. 用独立临时用户数据目录真实启动一次。
7. 保存官方备份后原子替换 `/Applications/Claude.app`。

任何预检失败都会在替换前停止；替换失败则自动回滚原应用。临时工作目录会自动清理。

官方备份位于：

```text
~/Library/Application Support/claude-chinese/backup/Claude.app
```

## 命令行

```bash
# 安装并启动
sudo /usr/bin/python3 ./LanguagePack.mac.py --user-home "$HOME" --launch

# 检查已安装中文包（包含隔离启动）
/usr/bin/python3 ./LanguagePack.mac.py --check --user-home "$HOME"

# 仅做静态健康检查
/usr/bin/python3 ./LanguagePack.mac.py --check --no-launch-check --user-home "$HOME"

# 卸载、恢复官方应用并启动
sudo /usr/bin/python3 ./LanguagePack.mac.py --uninstall --user-home "$HOME" --launch

# 完整演练安装流程，但不替换应用和配置
sudo /usr/bin/python3 ./LanguagePack.mac.py --dry-run --user-home "$HOME"
```

可通过 `--app /path/to/Claude.app` 验证其他副本。

## Claude 更新后的翻译同步

Claude 更新会覆盖语言包。先重新安装官方更新，再同步目录：

```bash
# 只报告可以迁移和待翻译的数量
/usr/bin/python3 ./sync_catalog.py --app /Applications/Claude.app

# 安全迁移到新版本并输出待翻译报告
/usr/bin/python3 ./sync_catalog.py \
  --app /Applications/Claude.app \
  --write \
  --missing-report ./missing-translations.json

# 更新 ion-dist 翻译分片
/usr/bin/python3 ./split_template.py
```

`sync_catalog.py` 同时使用 key 和规范化英文原文判断兼容性。key 相同但原文含义改变时，旧译文不会被复用；key 改变但英文原文唯一匹配时，译文可以安全迁移。

桌面外壳的人工增补保存在 `translated-zh-CN/desktop-shell/manual-translations.json`，以英文原文为索引，便于跨版本复用。

原项目的 AI 翻译工具仍保留，可选安装依赖后使用：

```bash
python3 -m pip install openai python-dotenv
cp .env.example .env
python3 ./translate_ai.py check all
```

请勿提交 `.env` 或 API Key。

## 测试

```bash
/usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 -m py_compile LanguagePack.mac.py sync_catalog.py
```

针对官方应用做发布前演练：

```bash
sudo /usr/bin/python3 ./LanguagePack.mac.py \
  --app /path/to/official/Claude.app \
  --user-home "$HOME" \
  --dry-run
```

## Windows

仓库保留上游 Windows PowerShell 与 `.bat` 入口：

```powershell
powershell -ExecutionPolicy Bypass -File .\LanguagePack.ps1
powershell -ExecutionPolicy Bypass -File .\LanguagePack.ps1 -Uninstall
```

本项目新增的外层签名保护、Team ID 验证、隔离启动和事务备份机制仅适用于 macOS。

## 已知限制

- 修改资源后无法继续使用 Anthropic 的外层 Developer ID 签名，因此外层应用使用本机临时签名。
- 与官方 Team ID 强绑定的外层 Keychain/Touch ID/WebAuthn 能力可能不可用；伪造 Team ID 或 Keychain entitlement 不是安全修复方法。
- Claude 自动更新会覆盖补丁，更新后需重新运行安装器。
- 安装器不会关闭 Gatekeeper，也不会修改系统全局安全策略。
- 新版本未翻译文案会显示英文，不会强行套用语义不确定的旧译文。

## 安全提示

- 只从 `claude.ai/download` 获取 Claude.app；本仓库不分发 Claude 二进制文件。
- 安装器不会读取或输出 Claude 登录令牌、API Key 或 Keychain 内容。
- 发布前请检查仓库中没有 `.env`、令牌、备份应用或 Claude 二进制文件。

## 许可与致谢

本项目依照 [CC BY-NC-SA 4.0](LICENSE) 发布，仅供非商业用途；衍生作品需署名并以相同方式共享。

- LifeActor：[Claude_zh-CN_LanguagePack](https://github.com/LifeActor/Claude_zh-CN_LanguagePack)
- Pheo Hu：[Claude_zh-CN_LanguagePack](https://github.com/pheohu-42/Claude_zh-CN_LanguagePack)
- RICK：原始中文语言包作者

详见 [NOTICE](NOTICE)。
