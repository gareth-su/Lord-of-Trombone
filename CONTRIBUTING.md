# 参与 Lord of Trombone

感谢帮助复现问题、改进界面或补充测试。请先读[实现结构](docs/development/architecture.md)与[验证边界](docs/development/validation.md)。项目分别提供 Windows x64 应用和源码包。

## 本地工作流

使用 64 位 Python 3.11–3.14。在源码根目录的 PowerShell 执行以下命令。逐帧演奏无需安装额外依赖。

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py tools/check.py
& $py -m pip install "pip>=25.1"
& $py -m pip install --only-binary=:all: --group test
& $py -m ruff check .
& $py tools/check.py --full
```

`tools/check.py` 在带中文和空格的临时目录解压公开源码，运行离线单元测试、示例预览、CLI 预演与 Windows 批处理入口检查。桌面用例通过 Qt 离屏平台运行。测试不依赖 Steam，不读取真实曲库，不发送桌面输入。未安装桌面依赖或 NumPy 时一般检查会跳过相应可选用例。完整检查遇到跳过项会失败。快速调试可使用 `python -m unittest tests.test_desktop` 或 `python -m unittest discover -s tests -t . -p "test_*.py"`。

[Windows 检查工作流](.github/workflows/checks.yml) 使用只读的仓库权限，固定 [actions/checkout](https://github.com/actions/checkout) 与 [actions/setup-python](https://github.com/actions/setup-python) 的提交版本。推送或提出合并请求后由托管平台执行，不发布制品。实机结果需另行记录。

## 变更约定

- 先写可重复的最小复现。优先用合成音符、受控帧快照、临时文件和模拟输入。禁止测试自行启动真实演奏。
- 逐帧播放器和命令行应保持标准库可用。修改时序时记录游戏版本、帧率、显示设置、首个异常时间、五档判定和退出行为。无法实机验证请标明。
- 保留版本、窗口、进程及输入模式检查。任何失败路径都必须释放已按下的键。不要提交写入游戏进程或编辑成绩的代码。
- 页面共用 `src/lord_of_trombone/ui/theme/widgets.py` 的颜色、字型、间距和焦点样式。新增状态要检查长文本、空数据、高 DPI、小窗口与键盘导航。窗口变更需要同步更新[面板指南](docs/guides/弹窗应用操作指南.md)。
- 更新界面示意图时在已安装 Qt 的环境中运行 `python tools/render_docs.py`。脚本离屏渲染开局前的演奏台、练习曲库和内置示例，曲库取材于示例音阶。提交前逐张检查截图与排版，避免公开个人曲目和路径。

## 构建 Windows 应用

在 Windows x64 上使用独立的 64 位 Python 3.12 环境。请从已检查的源码根目录运行。

```powershell
py -3.12 -m venv .build-win
$build = ".\.build-win\Scripts\python.exe"
& $build -m pip install "pip>=25.1"
& $build -m pip install --only-binary=:all: --group build
& $build tools/build_windows.py
```

[构建工具](tools/build_windows.py)使用[打包规则](tools/windows.spec)从公开源码清单的干净副本构建，禁止覆盖同名文件。重复测试可指定 `--out 新目录`。本地构建和 Windows 工作流的 Python 3.12 任务都会离屏运行两份成品。

| dist 下的文件 | 用途 |
| --- | --- |
| `Lord-of-Trombone-0.11.1-windows-x64.exe` | 单文件应用，启动时解包到临时目录 |
| `Lord-of-Trombone-0.11.1-windows-x64.zip` | 完整解压后启动 `Lord of Trombone/Lord of Trombone.exe`，保留相邻的 `_internal` |
| `Lord-of-Trombone-0.11.1.zip` | 下节单独构建的公开源码，顶层目录为 `Lord-of-Trombone-0.11.1` |
| 各文件旁的 `.sha256` | 用 `Get-FileHash -Algorithm SHA256 文件名` 复核 |

打包过程无需启动游戏，未签名，不自动发布。发布前需复核[第三方组件说明](licenses/NOTICE.md)，保留许可文本并随发行版提供对应版本的库源码。使用便携包可替换 `_internal` 下接口兼容的库。另行核实实机行为、签名与校验值，勿把本机私有目录整体上传。

## 通过 GitHub Releases 分发更新

1. 选择可信的公开仓库，先核验第三方许可、库源码提供方式、构建和校验结果。发布操作独立于构建和检查工作流，默认更新源为 `gareth-su/Lord-of-Trombone`。分支项目自行发布时，请核对 `lord_of_trombone.services.updates.DEFAULT_REPO` 和文档下载地址。
2. 建立正式 Release，标签与程序版本一致，格式为 `v0.11.1` 或 `0.11.1`。指定为最新正式发布，并写好纯文本用户说明。草稿与预发布不参与更新。
3. 以原名上传上表中的 Windows 单文件与便携包及各自的 `.sha256`。文件名中的版本号不带 `v`。源码 ZIP 单独提供。若签名改变了文件，必须重新计算并验证摘要。
4. 从隔离目录测试版本提示、取消、下载、校验与重启，同时覆盖更旧版本、相同版本和缺包。验证独立版保留备份、便携版可从原目录回退，用户曲库和设置仍在。

更新器根据当前选用的公开仓库和正式标签构造下载地址。以单文件版为例，地址格式为 `https://github.com/OWNER/REPO/releases/download/v0.11.1/Lord-of-Trombone-0.11.1-windows-x64.exe`。将 `OWNER/REPO` 和标签替换为实际值。便携版匹配同名 ZIP。不要改动 ZIP 内部的目录或程序名。

**从 SlidePilot 升级**时，请在发布说明中提醒用户手动下载并启动一次新品牌的应用。0.7.0 的更新器只识别旧文件名，不能直接安装这些新包。0.8.0 起使用新命名检查后续版本。两版共用 `%LOCALAPPDATA%\SlidePilot`，无需复制配置、索引或更新偏好。若仓库地址也有变化，用户需要在「关于与更新」中重新确认来源。

应用读取 [GitHub 最新发布接口](https://docs.github.com/en/rest/releases/releases#get-the-latest-release)，支持 [GitHub 发布资产](https://docs.github.com/en/rest/releases/assets) 的 SHA-256 摘要或同名校验文件。两者同时存在时必须一致。单个下载不超过 160 MiB。应用不请求 GitHub 凭据，无需添加个人令牌。

发布新版本时，同时更新[中文首页](README.md)和[英文首页](README.en.md)的版本号、EXE 与 ZIP 链接。确认两组下载地址与已发布附件逐字对应。更新演示时请仅使用空白环境和自带示例，保留静态图入口。发布说明也会在应用内以纯文本展示，避免依赖图片和表格。

## 构建和复核源码包

```powershell
python tools/release.py --list
python tools/release.py
python tools/release.py --verify
```

命令在 `dist/` 生成带版本号的 ZIP 与 SHA-256 校验文件，验证文件名、内容和摘要。脚本不推送、不联网、不递归打包工作目录。同名制品不同内容时默认停止，可用 `--out 新目录`。确认只更新本地生成物时再用 `--replace`。发新版时同步更新 `src/lord_of_trombone/core/cli.py` 的 `APP_VERSION`、`pyproject.toml` 的 `project.version` 和 [CHANGELOG](CHANGELOG.md)。版本一致性由测试检查。

复核已发布的源码 ZIP 时，请使用该版本标签的脚本和源码。主分支更新文档或图片后，即使应用版本相同，源码包摘要也会变化。

仓库默认忽略所有未批准的文件。新增应公开的源码、文档或素材时，同时修改 `tools/release.py` 的 `FILES` 与 `.gitignore` 的精确例外，检查 `git status` 和 `git diff --cached`。不要强制添加个人配置、曲库、报告、音频、封面、私人截图或转储。报告安全问题请参考[安全与隐私](SECURITY.md)。

提交内容须有权按本项目的 [MIT 许可证](LICENSE) 分发。
