<p align="center">
  <img src="docs/images/banner.jpg" width="100%" alt="Lord of Trombone">
</p>

<p align="center">
  <b>简体中文</b> · <a href="README.en.md">English</a>
  &nbsp; / &nbsp; <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/latest">版本与校验</a>
  &nbsp; / &nbsp; <a href="https://github.com/gareth-su/Lord-of-Trombone/issues/new/choose">反馈与建议</a>
</p>

## 项目介绍

**Lord of Trombone** 是一款为 Steam 版《长号冠军》开发的 Windows 开源工具，支持本地自定义曲和 Steam 创意工坊曲目。

在游戏里选好曲目，就能交给**演奏台**自动演奏，听听这首歌用长号吹出来的效果。你也可以在启动游戏前打开**曲库**，直接搜索已安装的曲目、查看谱面。

<p align="center">
  <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.11.1/Lord-of-Trombone-0.11.1-windows-x64.exe"><img src="docs/images/exe.png" width="32%" alt="下载独立版 EXE"></a>&nbsp;&nbsp;
  <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.11.1/Lord-of-Trombone-0.11.1-windows-x64.zip"><img src="docs/images/zip.png" width="32%" alt="下载便携版 ZIP"></a>
  <br>
  <sub>v0.11.1 &nbsp; · &nbsp; Windows x64 &nbsp; · &nbsp; Steam v1.30C &nbsp; · &nbsp; 中文界面</sub>
</p>

## 自动演奏

演奏台会根据游戏时钟自动对齐第一个音，按谱面控制音高、吹奏和换气。演奏时可以查看曲目进度，结束后在「本局表现」里查看得分、最高连击和各档判定。

<p align="center">
  <img src="docs/images/console.png" width="88%" alt="演奏台开局示意，已选中自动演奏，右下角为开始按钮">
</p>

## 查看曲库

首次打开应用时，曲库会自动收录本机曲目，之后每次启动都会在后台检查变化。你可以按曲名、作者或编号搜索，按来源筛选，也可以按音符数或时长排序。双击曲目就能预览谱面。

<p align="center">
  <img src="docs/images/library.png" width="88%" alt="曲库示例，列出五首练习曲的曲名、作者、来源、音符数和时长">
</p>

## 快速上手

1. **打开应用。** 独立版 EXE 双击即可运行。便携版 ZIP 请完整解压，打开文件夹里的 `Lord of Trombone.exe`，保留旁边的 `_internal` 文件夹。
2. **设置游戏。** 将音高控制设为「鼠标绝对位置」，关闭自动吹奏和反向吹奏。默认吹奏键是空格，改过键位的话，在演奏台选择相同的「吹奏键」。
3. **开始演奏。** 在游戏里选好歌，停在按回车就能开局的页面。回到演奏台点 **自动演奏 → 开始**，应用会切回游戏并按下回车。演奏时保持游戏在前台，松开鼠标和键盘。按 <kbd>Esc</kbd> 可中途停止跟随。

想自己开局，选择 **等待下一局 → 开始等待**。想再来一遍，结算后点 **等待重试**，在 120 秒内回到游戏点「重试」。

请在允许自动输入的个人练习中使用。游戏会按自身规则记录成绩和奖励。

[一局速查](docs/guides/每次演奏新歌流程.md) · [面板指南](docs/guides/弹窗应用操作指南.md) · [实测记录](docs/development/validation.md)

<details>
<summary><strong>曲库里找不到新歌？</strong></summary>

刚安装的曲目可以通过 **曲库 → 扫描曲库** 立即刷新。移动过游戏目录或换过硬盘时，在 **工具 → 本机环境** 重新检测或手动选择目录。按 <kbd>F1</kbd> 打开离线指南。

</details>

<details>
<summary><strong>下载校验与应用内更新</strong></summary>

Windows 版本未签名。下载时请核对发布者，将文件的 SHA-256 与[发布页](https://github.com/gareth-su/Lord-of-Trombone/releases/latest)的同名 `.sha256` 文件比对。

在 **帮助 → 关于与更新** 中点 **检查更新**。默认来源是 `gareth-su/Lord-of-Trombone`，可按需开启启动检查。选择 **下载更新**，校验通过后点 **重启并更新**。独立版保留旧程序备份，便携版保留原目录。[本地数据与版本回退](SECURITY.md)

</details>

<details>
<summary><strong>从源码运行</strong></summary>

在项目根目录用 64 位 Python 3.11–3.14 运行以下命令。

```powershell
python src/cli.py preview examples/simple_scale.tmb
python src/cli.py follow --dry-run
python tools/check.py
```

首次运行桌面版时，用 [scripts/setup_app.bat](scripts/setup_app.bat) 安装依赖，之后用 [scripts/launch_app.bat](scripts/launch_app.bat) 启动。[命令行指南](docs/guides/使用指南.md)介绍曲库索引、诊断和演奏命令。

</details>

## 开源与反馈

[反馈故障或提建议](https://github.com/gareth-su/Lord-of-Trombone/issues/new/choose) · [实现结构](docs/development/architecture.md) · [参与开发](CONTRIBUTING.md) · [变更记录](CHANGELOG.md) · [安全与隐私](SECURITY.md)

项目代码采用 [MIT 许可证](LICENSE)。Windows 应用附带[第三方许可](licenses/NOTICE.md)。项目独立开发，与游戏开发者及 Steam 无隶属关系。
