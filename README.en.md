# Lord of Trombone

[简体中文](README.md) · [User guide (Chinese)](弹窗应用操作指南.md) · [CLI (Chinese)](使用指南.md) · [Validation](docs/validation.md)

Lord of Trombone follows a local custom or Steam Workshop song in Trombone Champ. Choose the song in the game and select **自动演奏** and click **开始** in the console. The player reads the active chart and game clock to control pitch, articulation and breathing. It aligns the first note automatically.

![The Chinese desktop console on first launch](docs/console.png)

**Windows x64** · [Standalone EXE](https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.10.1/Lord-of-Trombone-0.10.1-windows-x64.exe) · [Portable ZIP](https://github.com/gareth-su/Lord-of-Trombone/releases/download/v0.10.1/Lord-of-Trombone-0.10.1-windows-x64.zip) · [Releases and checksums](https://github.com/gareth-su/Lord-of-Trombone/releases/latest)

## Requirements and setup

- Windows x64 and the verified Steam build of Trombone Champ v1.30C.
- Open **`Lord-of-Trombone-0.10.1-windows-x64.exe`** directly. No Python installation is required. For the portable ZIP, extract the entire folder and run `Lord of Trombone.exe` next to `_internal`. These builds are unsigned. Verify SHA-256 against a trusted source. See [third-party notices](licenses/NOTICE.md).
- Both builds use `%LOCALAPPDATA%\SlidePilot` for the optional `config.json` and the private `charts_index.json`. The app builds the index automatically. No file migration is needed. Open the new app manually when upgrading from SlidePilot. Older clients only recognize assets under the old name.
- For source development use 64-bit Python 3.11–3.14. Run [setup_app.bat](setup_app.bat) once, then [launch_app.bat](launch_app.bat). See [Windows builds](CONTRIBUTING.md) for packaging.
- The command-line player uses the Python standard library. Run from the project root. These checks work without the game.

```powershell
python trombone_autoplay.py preview examples/simple_scale.tmb
python trombone_autoplay.py follow --dry-run
python tools/check.py
```

## Play a song

1. Use absolute mouse positioning for pitch. Turn off automatic and reverse blowing. The default blow key is Space. Use **吹奏键** on the console or **工具 → 本次吹奏键** to change it for the current session.
2. Select a custom song and leave the game where Enter starts it. Select **自动演奏**, then click **开始**, or run `python trombone_autoplay.py follow`. The player focuses the verified window and sends one Enter.
3. Keep the game in the foreground. Press **Esc** to stop. Leaving, pausing, resizing or moving the game window can also end the task. The song may continue in the game.
4. Check the console for the five judgment counts, score and highest combo. To replay from the results screen, click **等待重试** or run `python trombone_autoplay.py follow --wait-for-game --timeout 120`. Click Retry in the game within two minutes.

Drag the crown title bar to move the window. Double-click it to maximize or restore. To reduce animation for this session, choose **减少动效（本次）** in the question mark menu. Background motion pauses during playback and while the app is inactive.

Skip the setup tips for this session with **本次跳过**. Choosing **不再提示** saves this preference in `onboarding.json`. Reopen the instructions from **帮助 → 游戏设置指引**. If playback stops, the console shows the reason and a suggested action. Switching to Space applies only to this session. The highlighted retry button waits for you to start a new round in the game.

For a manual start, select **等待下一局** and click **开始等待** before starting the song in the game. The left panel shows measured song time during playback and the perfect judgment rate after a complete run. Once the setup tips are dismissed, the console provides shortcuts to the sample, local files and the compatibility check.

## Inspect charts

Open **曲库 → 查看示例** to inspect the bundled scale offline. Wider notes show pitch names. Hover for pitch and duration, drag to move or scroll to zoom. Short notes of up to 120 ms are coral. **开局时核对** on a local TMB preview selects a one-time comparison against the game chart. Choose the same song in the game. A mismatch stops the player before blowing, though the game may already have started.

![Offline preview of the bundled example](docs/preview.png)

The app locates Steam and the game on startup. Open **工具 → 本机环境** to view folders, run detection again or pick a location. Choose **恢复自动** to clear a manual selection without deleting any files. The file picker starts in the last folder used to open a chart successfully, then tries custom songs, Workshop and Documents in order. Manual selections and the last folder stay in the local `locations.json` file.

The first launch discovers custom and Workshop charts. Later launches display the cached list immediately and check for additions, edits and removals in the background. Playback takes priority. To refresh during a session, use **曲库 → 扫描曲库**. Playback works without the library. `python trombone_autoplay.py list --summary-only` builds a private local index. `python trombone_autoplay.py play 1 --auto-sync` checks the chart with ID 1 in that index. Run `python trombone_autoplay.py doctor` to verify the running game and read access without focusing it or sending input.

## About and updates

Open **帮助 → 关于与更新** and select **检查更新**. The default source is `gareth-su/Lord-of-Trombone`. Custom sources are preserved. Clear the current source with × and select **恢复官方** to restore the project repository. Users of 0.8.0 through 0.10.0 can enter the repository name manually. Startup checks are off by default and only notify you. Select **下载更新** to download a matching stable release, then **重启并更新** after SHA-256 verification. The standalone build keeps a backup, the portable build starts in a sibling folder, and the source edition only checks for updates. Verify the owner independently. The checksum does not authenticate the publisher.

The help menu also provides offline license texts, permissions, the local data folder and an option to clear only the chart index. Update requests disclose the repository, your IP address and the app version to GitHub. Disabling or removing the update source has no effect on playback.

## Scope and limits

The player reads the supported game process and sends ordinary Windows input. It does not modify game memory or saves. **The game may record scores and rewards.** Use it only for permitted personal practice. Do not submit automated scores as human play.

A perfect result requires every judgment and a successful exit. Timing issues, frame drops and malformed charts can affect accuracy. See the [historical game results and limits](docs/validation.md). Version 0.2.0 removes manual alignment, cursor calibration and screen-based synchronization. Only `input_mode` is read from existing player settings.

The source archive omits private settings, song libraries, audio and game assets. The player has no telemetry. The separate [chart drafting tool](docs/chart-drafts.md) can download models.

Project code is available under the [MIT license](LICENSE). Third-party dependencies retain their own licenses. Lord of Trombone is an independent project unaffiliated with the game developer or Steam. See [contributing](CONTRIBUTING.md) and [security](SECURITY.md).
