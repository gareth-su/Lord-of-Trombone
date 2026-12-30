<p align="center">
  <img src="docs/images/banner.jpg" width="100%" alt="Lord of Trombone">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <b>English</b>
  &nbsp; / &nbsp; <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/latest">Releases & checksums</a>
  &nbsp; / &nbsp; <a href="https://github.com/gareth-su/Lord-of-Trombone/issues/new/choose">Feedback</a>
</p>

## About the project

**Lord of Trombone** is an open-source Windows companion for the Steam edition of Trombone Champ. It supports local custom songs and tracks from the Steam Workshop.

Pick a song in the game and let the **console** play it for you. You can also open the **library** while the game is closed to search both collections and preview a chart before you play.

<p align="center">
  <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.11.1/Lord-of-Trombone-0.11.1-windows-x64.exe"><img src="docs/images/exe.png" width="32%" alt="Download standalone EXE"></a>&nbsp;&nbsp;
  <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.11.1/Lord-of-Trombone-0.11.1-windows-x64.zip"><img src="docs/images/zip.png" width="32%" alt="Download portable ZIP"></a>
  <br>
  <sub>v0.11.1 &nbsp; · &nbsp; Windows x64 &nbsp; · &nbsp; Steam v1.30C &nbsp; · &nbsp; Chinese UI</sub>
</p>

## Autoplay

The console uses the game clock to time the first note, then follows the chart for pitch, articulation and breathing. Track the song’s progress as it plays and check **本局表现** (Round results) for your score, highest combo and judgment counts afterward.

<p align="center">
  <img src="docs/images/console.png" width="88%" alt="Console example with Autoplay selected and the yellow Start button at the bottom right">
</p>

## Browse your library

The app finds installed songs on first launch and checks for changes in the background each time you open it. Search by title, artist or ID, filter by source, or sort by note count or duration. Double-click a track to preview its chart.

<p align="center">
  <img src="docs/images/library.png" width="88%" alt="Sample library showing five practice charts with title, artist, source, note count and duration">
</p>

## Quick start

1. **Open the app.** Double-click the standalone EXE. For the portable ZIP, extract the entire folder and run `Lord of Trombone.exe` with `_internal` beside it.
2. **Set up the game.** Use absolute mouse position for pitch. Turn off automatic and inverted blowing. Space is the default blow key. If you changed it, select the same key under **吹奏键** on the console.
3. **Start the song.** Choose a track in the game and stop at the screen where Enter starts it. Select **自动演奏 → 开始** (Autoplay → Start) on the console. The app switches back to the game and presses Enter. Leave the game in focus and take your hands off the mouse and keyboard. Press <kbd>Esc</kbd> to stop autoplay.

To start the song yourself, choose **等待下一局 → 开始等待** (Wait for next round → Start waiting). To play it again, click **等待重试** (Wait for retry) after the results, then select Retry in the game within 120 seconds.

Use autoplay for personal practice where automated input is permitted. The game can record scores and rewards.

[Quick reference in Chinese](docs/guides/每次演奏新歌流程.md) · [Desktop guide in Chinese](docs/guides/弹窗应用操作指南.md) · [Test results](docs/development/validation.md)

<details>
<summary><strong>Missing a song?</strong></summary>

Choose **曲库 → 扫描曲库** (Library → Scan) to pick up a new track immediately. If you moved the game or changed drives, open **工具 → 本机环境** (Tools → Local setup) to detect or choose the folders. Press <kbd>F1</kbd> for the offline guide.

</details>

<details>
<summary><strong>Verify a download and update the app</strong></summary>

The Windows builds are unsigned. Verify the publisher and compare the SHA-256 of your download with the matching `.sha256` file on the [release page](https://github.com/gareth-su/Lord-of-Trombone/releases/latest).

Open **帮助 → 关于与更新 → 检查更新** (Help → About and updates → Check for updates). The default source is `gareth-su/Lord-of-Trombone`. Startup checks are optional. Select **下载更新** (Download update), then **重启并更新** (Restart and update) after verification. The standalone app keeps a backup, and the portable app keeps its original folder. [Local data and rollback](SECURITY.md)

</details>

<details>
<summary><strong>Run from source</strong></summary>

Run these commands from the project root with 64-bit Python 3.11–3.14.

```powershell
python src/cli.py preview examples/simple_scale.tmb
python src/cli.py follow --dry-run
python tools/check.py
```

For the desktop app, install dependencies with [scripts/setup_app.bat](scripts/setup_app.bat), then use [scripts/launch_app.bat](scripts/launch_app.bat). The [CLI guide](docs/guides/使用指南.md) covers indexing, diagnostics and playback.

</details>

## Contribute

[Report a bug or suggest a feature](https://github.com/gareth-su/Lord-of-Trombone/issues/new/choose) · [Architecture](docs/development/architecture.md) · [Build and contribute](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Security and privacy](SECURITY.md)

The code is licensed under [MIT](LICENSE). Windows builds include [third-party notices](licenses/NOTICE.md). This independent project is unaffiliated with the game developer or Steam.
