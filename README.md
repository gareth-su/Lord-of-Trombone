<p align="center">
  <img src="docs/images/banner.jpg" width="100%" alt="Lord of Trombone">
</p>

<p align="center">
  <b>简体中文</b> · <a href="README.en.md">English</a>
  &nbsp; / &nbsp; <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/latest">版本与校验</a>
  &nbsp; / &nbsp; <a href="https://github.com/gareth-su/Lord-of-Trombone/issues/new/choose">反馈与建议</a>
</p>

<p align="center">
  <strong>《长号冠军》自动演奏与谱面预览工具</strong><br>
  在游戏里选好自定义曲或创意工坊曲目，演奏台会跟着游戏时钟自动对齐首音。
</p>

<p align="center">
  <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.11.0/Lord-of-Trombone-0.11.0-windows-x64.exe"><img src="docs/images/exe.png" width="32%" alt="下载独立版 EXE"></a>&nbsp;&nbsp;
  <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.11.0/Lord-of-Trombone-0.11.0-windows-x64.zip"><img src="docs/images/zip.png" width="32%" alt="下载便携版 ZIP"></a>
  <br>
  <sub>v0.11.0 &nbsp; · &nbsp; Windows x64 &nbsp; · &nbsp; Steam v1.30C &nbsp; · &nbsp; 中文界面</sub>
</p>

## 第一局

1. **下载并打开。** 选黄色的 **EXE**，双击即可运行，无需安装 Python。用 **ZIP** 时请完整解压，运行文件夹里的 `Lord of Trombone.exe`，保留旁边的 `_internal`。当前版本未签名，请核对发布者和同名 `.sha256`。
2. **设置游戏。** 音高控制选「鼠标绝对位置」，关闭自动吹奏和反向吹奏。默认用空格吹奏。改过按键的话，在演奏台的「吹奏键」里选同一个键。
3. **选好歌，点开始。** 在游戏里停在按回车即可开局的页面，回到演奏台点 **自动演奏 → 开始**。应用会切回游戏并按一次回车。保持游戏在前台，松开鼠标和键盘。无需重新选谱或等曲库扫完。

按 <kbd>Esc</kbd> 停止跟随。切出游戏、暂停、移动窗口或改变窗口大小也会中止跟随，游戏里的歌曲可能继续播放。

> 仅用于允许自动输入的个人练习。游戏会按自身规则记录成绩和奖励。请勿用于竞赛或把自动演奏成绩作为手工成绩提交。

[一局速查](docs/guides/每次演奏新歌流程.md) · [面板指南](docs/guides/弹窗应用操作指南.md) · [演奏台静态图](docs/images/console.png) · [实测记录与限制](docs/development/validation.md)

## 放大最后两秒，看看滑音怎么走

打开 **曲库 → 查看示例**，不用启动游戏。示例音阶的最后一个音从 E4 滑到 C5，历时 750 毫秒。预览只读，不会触发演奏。

![在曲库打开示例，切到两秒视图，拖动底部概览查看末尾滑音的音高与时值](docs/images/tour.gif)

滚轮缩放，拖动下方概览定位，指向音符查看详情。黄色是普通音，绿色是滑音，红色标出不超过 120 毫秒的短音。[查看静态谱面](docs/images/preview.png)

## 演奏台速查

| 想做什么 | 在哪里操作 |
| --- | --- |
| 自己决定何时开局 | **等待下一局 → 开始等待**，再回游戏开始 |
| 原曲再来一遍 | 结算后点 **等待重试**，120 秒内在游戏里点「重试」 |
| 确认游戏与本地 TMB 一致 | 预览文件时点 **开局时核对**。开局后若不一致，工具不会吹奏 |
| 找不到刚装的歌 | **曲库 → 扫描曲库**。换过盘符可在 **工具 → 本机环境** 重新检测或手选目录 |
| 无法演奏或中途停止 | **工具 → 检查游戏** 核对游戏版本与读取权限，按 <kbd>F1</kbd> 看离线指南 |
| 关掉装饰动画 | 右上角问号菜单 → **减少动效（本次）** |

<details>
<summary><strong>曲库、设置和更新</strong></summary>

首次启动会定位 Steam、游戏和谱面目录。后续启动先显示缓存，再在后台核对曲目变化。演奏时暂停检查，结束后补查。设置和索引沿用 `%LOCALAPPDATA%\SlidePilot`，无需复制到应用目录。手选目录和最近打开谱面的文件夹保存在本机 `locations.json`。

打开 **帮助 → 关于与更新 → 检查更新**。默认来源为 `gareth-su/Lord-of-Trombone`，启动检查默认关闭。自定义来源会保留，清除后可点「恢复官方」。0.8.0 至 0.10.0 用户可填写上述仓库名再检查，SlidePilot 0.7.0 及更早版本请手动下载。

核对发布者，点 **下载更新**，校验通过后选择 **重启并更新**。独立版保留旧版备份，便携版解压到相邻新目录，源码版仅提示。[更新与回退](SECURITY.md)

</details>

<details>
<summary><strong>如何跟随首音，为什么偶尔会漏音？</strong></summary>

面板空闲时只检测游戏窗口。开始后核验游戏版本，以只读权限读取谱面、时钟、输入设置和判定，通过 Windows 鼠标与键盘控制音高、吹奏和换气。版本不匹配时停止。工具不写入游戏内存、分数或存档。

帧率、卡顿、设置和谱面质量都会影响结果。只有收到完整结算、全部判定为完美且任务正常退出时，面板才显示「全曲完美」。[实现结构](docs/development/architecture.md) · [已知反例](docs/development/validation.md)

演奏器无遥测，不上传日志、曲库或成绩。检查和下载更新会连接 GitHub。独立的[制谱草稿工具](docs/development/chart-drafts.md)可能按需下载模型。提交反馈前请移除个人路径、曲名和账号信息。[安全与隐私](SECURITY.md)

</details>

<details>
<summary><strong>从源码运行</strong></summary>

在项目根目录用 64 位 Python 3.11–3.14 运行以下命令，只需标准库。

```powershell
python src/cli.py preview examples/simple_scale.tmb
python src/cli.py follow --dry-run
python tools/check.py
```

首次启动桌面版运行 [scripts/setup_app.bat](scripts/setup_app.bat) 安装依赖，之后用 [scripts/launch_app.bat](scripts/launch_app.bat)。[命令行指南](docs/guides/使用指南.md)覆盖曲库索引、诊断和演奏命令。

</details>

## 开源与反馈

[反馈故障或提建议](https://github.com/gareth-su/Lord-of-Trombone/issues/new/choose) · [参与开发与打包](CONTRIBUTING.md) · [变更记录](CHANGELOG.md) · [安全报告](SECURITY.md)

项目代码采用 [MIT 许可证](LICENSE)。Windows 应用附带[第三方许可](licenses/NOTICE.md)。项目独立开发，与游戏开发者及 Steam 无隶属关系。源码不含游戏文件、玩家曲库或音频。
