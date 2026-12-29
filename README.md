# Lord of Trombone

[English](README.en.md) · [一局速查](每次演奏新歌流程.md) · [面板指南](弹窗应用操作指南.md) · [命令行](使用指南.md) · [验证记录](docs/validation.md) · [参与开发](CONTRIBUTING.md)

**在《长号冠军》里选好一首自定义曲，回到演奏台，选「自动演奏」再点「开始」。** Lord of Trombone 读取当前谱面与游戏时钟，跟随每一帧控制音高、吹奏和换气。首音自动对齐。无需再选一次文件、等待扫描或创建配置。

![Lord of Trombone 演奏台，初次打开且游戏未启动](docs/console.png)

**Windows x64 下载**　[单文件 EXE](https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.10.1/Lord-of-Trombone-0.10.1-windows-x64.exe) · [便携 ZIP](https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.10.1/Lord-of-Trombone-0.10.1-windows-x64.zip) · [版本记录与校验文件](https://github.com/gareth-su/Lord-of-Trombone/releases/latest)

## 开始第一局

适用于 **Windows x64、Steam 版 Trombone Champ v1.30C**。支持本地自定义曲和创意工坊曲。

1. 双击 **`Lord-of-Trombone-0.10.1-windows-x64.exe`** 打开应用。无需安装 Python、联网安装组件或运行脚本。若使用同名便携 ZIP，请完整解压，双击 `Lord of Trombone.exe`，保留同目录下的 `_internal` 文件夹。
2. 在游戏中将音高控制设为**鼠标绝对位置**，关闭自动吹奏和反向吹奏。默认吹奏键为空格，可在演奏台的「吹奏键」菜单临时更改，和工具页同步。
3. 选好曲目，停在回车可以触发「开始」的页面。在演奏台选择 **自动演奏**，点击 **开始**，它会切回游戏并按一次回车。请保持游戏在前台，松开鼠标和键盘。
4. 结束后回面板核对判定、得分和最高连击。需要中断时按 **Esc**。切出游戏、暂停或移动和缩放游戏窗口也会中止跟随，歌曲可能继续播放。

**曲库会自动更新。** 首次启动自动查找本机自定义曲和 Steam 创意工坊曲目。再次启动先显示缓存，再在后台核对增删和修改。开演时检查会暂停，结束后自动补查。运行期间刚装好新歌可点「曲库 → 扫描曲库」立即刷新。

**首次打开无需填路径。** 应用会识别本机 Steam、游戏安装目录和谱面目录。换盘或安装位置有误时，打开「工具 → 本机环境」，点「重新检测」或单独选择目录。「打开谱面」优先回到上次成功打开文件的位置，首次使用依次查找自定义曲、创意工坊和系统文档目录。

新版沿用原数据目录，无需迁移文件。应用版在 `%LOCALAPPDATA%\SlidePilot` 读取可选的 `config.json` 并保存 `charts_index.json`。手动指定的目录和最近打开谱面的文件夹保存在本机 `locations.json`。从 SlidePilot 0.7.0 或更早版本升级时，请手动打开新版应用一次。那些版本的更新器只识别旧名称的发布文件。请勿把个人数据打进分享包。

拖动顶部皇冠标题栏可移动窗口，双击可最大化或还原。需要减少动画时，打开右上角问号菜单，勾选「减少动效（本次）」。演奏和切到后台时，装饰动画会暂停。

首次设置提示可跳过。选择「不再提示」后，仍可在右上角「帮助」菜单查看「游戏设置指引」。发生中断时按主页提示处理。改用空格仅本次运行有效，不会自动重开。

演奏时左侧显示曲内时间和进度，完整结算后显示完美率。点 **等待重试**，再于 120 秒内在游戏里点「重试」。换曲时点 **切换模式**。如果想从第一局就自己开局，选择 **等待下一局 → 开始等待**，再到游戏里确认。两种方式都会自动跟随首音。

## 无需打开游戏就能试用

打开 **曲库 → 查看示例**。跳过首次提示后也可从演奏台直接打开示例。曲名下方可查看音符数、末音时间和密度。指向音符查看音高、起点和时值，滚轮缩放，拖动底部概览定位。黄色是普通音，绿色是滑音，红色标出不超过 120 毫秒的短音。预览操作不会发起演奏。

![自带的上行音阶与滑音示例](docs/preview.png)

按 **F1** 查看离线指南。打开 **工具 → 运行自检** 检查演奏逻辑。使用源码版时，可在项目根目录用 PowerShell 执行以下命令，仅需 64 位 Python 3.11–3.14 的标准库。

```powershell
python trombone_autoplay.py preview examples/simple_scale.tmb
python trombone_autoplay.py follow --dry-run
python tools/check.py
```

需要从源码启动桌面版时，首次运行 [setup_app.bat](setup_app.bat) 安装依赖，之后用 [launch_app.bat](launch_app.bat)。[构建 Windows 应用](CONTRIBUTING.md)需要完整源码。

## 常用入口

| 目的 | 桌面面板 | 命令行 |
| --- | --- | --- |
| 检查窗口、版本和只读权限 | 工具 → 检查游戏 | `python trombone_autoplay.py doctor` |
| 自动开局 | 演奏台 → 自动演奏 → 开始 | `python trombone_autoplay.py follow` |
| 等待重试 | 演奏台 → 等待下一局 → 开始等待 | `python trombone_autoplay.py follow --wait-for-game --timeout 120` |
| 更新本机索引 | 曲库 → 扫描曲库 | `python trombone_autoplay.py list --summary-only` |
| 核对指定文件 | TMB 预览 → 开局时核对 → 演奏台 | `python trombone_autoplay.py play 1 --auto-sync` |
| 查看短音与密度 | 曲库 → 预览谱面 | `python trombone_autoplay.py analyze 1` |

编号 1 仅为示例，以扫描后的本机索引为准。核对文件时仍需在游戏中选好同一首歌。点开局后才有游戏谱面可供核对，不一致时拒绝吹奏。仅使用键盘可打开[终端菜单](autoplay_menu.bat)。

## 关于与更新

右上角 **帮助 → 关于与更新** 可查看版本和变更记录。点 **检查更新** 即可查询 `gareth-su/Lord-of-Trombone` 的正式版本。首次使用无需填写地址，启动检查默认关闭。已保存的自定义来源和检查偏好会保留。点地址旁的 × 可清除来源并关闭启动检查，点「恢复官方」可重新使用项目仓库。0.8.0 至 0.10.0 用户可先填写 `gareth-su/Lord-of-Trombone` 再检查更新。

核对发布者、版本和说明，点 **下载更新**。校验成功后手动选择 **重启并更新**。独立版原位替换，旁边保留旧版备份。便携版解压到相邻的新版本目录，保留原版。源码版仅提示，不写入源码。详情见[更新与分发](CONTRIBUTING.md)和[安全与隐私](SECURITY.md)。

同一菜单下可查看 **隐私与权限**、**本地数据** 和 **开源许可**。清除曲库缓存需要再次确认，只删除本机索引，下一次启动自动重建。

## 支持范围与隐私

- 工作原理见[实现结构](docs/architecture.md)。面板空闲时对游戏只检测窗口。开始演奏后核验目标和游戏版本，以只读权限获取谱面、时钟、输入设置及判定，通过 Windows 鼠标与按键控制演奏。版本不匹配时停止。
- 工具不修改游戏内存、分数或存档。**游戏本身会记录成绩和奖励。** 请仅在允许自动输入的个人练习中使用，不要用于竞赛或提交为人工成绩。
- 只有收到完整结算、全部判定为完美且任务正常退出时，面板才显示「全曲完美」。帧率、卡顿、控制设置和谱面质量都会影响结果。[历史实机记录与已知反例](docs/validation.md)
- 0.2.0 已移除手测首音、热键对齐、鼠标点位校准和视觉同步等旧流程。保留旧配置时只读取 `input_mode`。请参阅[迁移说明](CHANGELOG.md)。
- 演奏器无遥测，不上传日志或成绩。检查与下载更新会访问 GitHub。源码包不含游戏、实际曲目、音频、个人曲库、配置或模型。独立的[制谱草稿工具](docs/chart-drafts.md)可能按需下载模型。

## 开发与许可

[本地构建和贡献](CONTRIBUTING.md) · [安全与隐私](SECURITY.md) · [变更记录](CHANGELOG.md)

Windows 应用附带[第三方组件与许可说明](licenses/NOTICE.md)。当前构建未签名，获取时请核对可信来源提供的 SHA-256。

项目代码采用 [MIT 许可证](LICENSE)。图标、示例音阶和界面绘图代码随源码提供，项目材料与第三方组件的说明见[实现结构](docs/architecture.md)。本项目与游戏开发者及 Steam 无隶属关系。商标、游戏、曲目和第三方软件的权利归各自权利人。
