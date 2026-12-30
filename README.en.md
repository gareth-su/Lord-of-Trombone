<p align="center">
  <img src="docs/images/banner.jpg" width="100%" alt="Lord of Trombone">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <b>English</b>
  &nbsp; / &nbsp; <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/latest">Releases & checksums</a>
  &nbsp; / &nbsp; <a href="https://github.com/gareth-su/Lord-of-Trombone/issues/new/choose">Feedback</a>
</p>

<p align="center">
  <strong>Autoplay and chart preview for Trombone Champ.</strong><br>
  Pick a custom or Workshop song in the game. The player follows the game clock from the first note.
</p>

<p align="center">
  <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.11.0/Lord-of-Trombone-0.11.0-windows-x64.exe"><img src="docs/images/exe.png" width="32%" alt="Download standalone EXE"></a>&nbsp;&nbsp;
  <a href="https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.11.0/Lord-of-Trombone-0.11.0-windows-x64.zip"><img src="docs/images/zip.png" width="32%" alt="Download portable ZIP"></a>
  <br>
  <sub>v0.11.0 &nbsp; · &nbsp; Windows x64 &nbsp; · &nbsp; Steam v1.30C &nbsp; · &nbsp; Chinese UI</sub>
</p>

## Play your first song

1. **Open the app.** Double-click the yellow **EXE** download. No Python installation is needed. For the **ZIP**, extract the entire folder, then run `Lord of Trombone.exe` with `_internal` beside it. The Windows builds are unsigned. Verify the publisher and compare the file with its matching `.sha256`.
2. **Set up the game.** Use absolute mouse position for pitch. Turn off automatic and inverted blowing. If you use a key other than Space, choose the same key under **吹奏键** on the console.
3. **Pick a song in the game.** Stop where Enter starts the song. In the console, choose **自动演奏 → 开始** (Autoplay → Start). The app returns to the game and presses Enter once. Leave the game in focus and take your hands off the mouse and keyboard. You can start while the library is scanning.

Press <kbd>Esc</kbd> to stop following. Switching away, pausing, moving or resizing the game window can also stop the player. The song may continue in the game.

> Use only for personal practice where automated input is allowed. The game can record scores and rewards. Keep automated scores out of competitions and never submit them as human play.

[Console screenshot](docs/images/console.png) · [Test results and known limits](docs/development/validation.md) · [Full guide in Chinese](docs/guides/弹窗应用操作指南.md)

## Zoom in on the last two seconds

Open **曲库 → 查看示例** (Library → Sample) without launching the game. The last note of the bundled scale slides from E4 to C5 in 750 ms. Previewing a chart never starts playback.

![Open the bundled scale, zoom to two seconds, drag the overview and inspect the final slide](docs/images/tour.gif)

Scroll to zoom, drag the overview to move and hover to inspect a note. Yellow marks regular notes, mint marks slides and coral marks notes up to 120 ms long. [Still image of the chart](docs/images/preview.png)

## Find your way around the Chinese UI

| Task | Controls |
| --- | --- |
| Start the song yourself | **等待下一局 → 开始等待**, then start in the game |
| Retry the same chart | Click **等待重试** after results, then Retry in the game within 120 seconds |
| Compare a local TMB with the game | Select **开局时核对** in the preview. A mismatch stops blowing after the game starts |
| Find newly installed charts | **曲库 → 扫描曲库** rescans the library. **工具 → 本机环境** lets you detect or choose folders |
| Diagnose a failed start | **工具 → 检查游戏** checks version and read access. <kbd>F1</kbd> opens the offline guide |
| Reduce motion | Open the question mark menu and select **减少动效（本次）** for this session |

<details>
<summary><strong>Library, settings and updates</strong></summary>

The first launch locates Steam, the game and chart folders. Later launches show the cached library and check for changes in the background. Scans pause during play. Settings and the index stay in `%LOCALAPPDATA%\SlidePilot`. Manual locations and the most recent chart folder are stored locally in `locations.json`.

Open **帮助 → 关于与更新 → 检查更新** to check for stable releases. The default repository is `gareth-su/Lord-of-Trombone`. Startup checks are off by default. Custom sources are preserved. Clear the source and choose **恢复官方** to restore the default. For versions 0.8.0 through 0.10.0, enter the repository name manually. For SlidePilot 0.7.0 or earlier, download the new app yourself.

Verify the publisher before choosing **下载更新** (Download). After SHA-256 verification, select **重启并更新** (Restart and update). The standalone build keeps a backup. The portable build starts in a new sibling folder. The source edition only checks for updates. [Rollback instructions](SECURITY.md)

</details>

<details>
<summary><strong>How synchronization works and what affects accuracy</strong></summary>

While idle, the console only checks for the game window. At start it verifies the game version and reads the chart, clock, controls and judgments from the game process. It sends Windows mouse and keyboard input for pitch, blowing and breathing. It stops on unsupported versions and never writes to game memory, scores or saves.

Frame drops, input settings and malformed charts can affect accuracy. A perfect result requires complete results, every judgment marked perfect and a successful exit. [Architecture](docs/development/architecture.md) · [Known counterexamples](docs/development/validation.md)

The player has no telemetry and never uploads your library, logs or scores. Update requests disclose your IP address, repository and app version to GitHub. The separate [chart drafting tool](docs/development/chart-drafts.md) can download models. Remove private paths, song names and account details from reports. [Security and privacy](SECURITY.md)

</details>

<details>
<summary><strong>Run from source</strong></summary>

From the repository root with 64-bit Python 3.11–3.14, these checks use only the standard library.

```powershell
python src/cli.py preview examples/simple_scale.tmb
python src/cli.py follow --dry-run
python tools/check.py
```

For the desktop app, install dependencies with [scripts/setup_app.bat](scripts/setup_app.bat), then use [scripts/launch_app.bat](scripts/launch_app.bat). The [CLI guide](docs/guides/使用指南.md) covers indexing, diagnostics and playback.

</details>

## Contribute

[Report a bug or suggest a feature](https://github.com/gareth-su/Lord-of-Trombone/issues/new/choose) · [Build and contribute](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Security reports](SECURITY.md)

Code is licensed under [MIT](LICENSE). Windows builds include [third-party notices](licenses/NOTICE.md). This independent project is unaffiliated with the game developer or Steam. The source package excludes game files, personal libraries and audio.
