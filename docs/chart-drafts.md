# 可选的制谱草稿工具

[制谱脚本](../trombone_chart_pipeline.py) 与逐帧演奏相互独立。演奏已安装曲目时可跳过整篇。

制谱从有权使用的本地录音提取人声、对齐文字、估计音高并生成候选音符。歌词识别、切分与音高估计均需人工复核。请为每次尝试使用新的输出目录，避免覆盖已有草稿。

## 先检查入口

```powershell
python trombone_chart_pipeline.py generate --help
python trombone_chart_pipeline.py batch --help
```

[auto_chart.bat](../auto_chart.bat) 可接收拖入的音频路径。完整制谱需要单独准备依赖与模型，建议使用独立环境。源代码包不附带任何录音、歌词、模型或商业游戏文件。

| 阶段 | 依赖与选择 |
| --- | --- |
| 音频转换、分析 | FFmpeg 或 imageio-ffmpeg，NumPy、SciPy 与 librosa |
| 人声 | 使用 `--vocal-stem` 提供本地人声，或按需安装 Demucs |
| 对齐 | `--alignment-csv` 优先。也可提供歌词与 MFA，或选择 WhisperX、faster-whisper |
| 音高 | `--pitch-provider pyin` 使用 librosa，另一选项为 CREPE |
| 封面 | Pillow |

第三方工具可能需要下载模型或字典。使用前自行确认资源许可和运行环境。下例假设已有本地音频、人声分轨和对齐 CSV。

```powershell
python trombone_chart_pipeline.py generate --audio input.wav --vocal-stem voice.wav --alignment-csv alignment.csv --pitch-provider pyin --bpm 120 --out-dir drafts/first
```

音频和人声文件必须可读。起点须早于音频结束时间，时长为零表示一直取到结尾，前奏可为零。未得到对齐结果或选定区间没有音符时停止生成。请给草稿单独指定输出目录，已有的同名草稿文件可能被替换。不要把输入文件放在输出文件的位置。

批处理的输入和输出目录需要分开。递归扫描会跳过输入目录下的输出树。同一批次中重名的曲目使用相对路径生成不同的目录名和曲目标识。若有单曲失败，请查看汇总报告，批处理会返回非零退出码。

生成目录可含 `song.tmb`、`song.ogg`、`bg.png`、`align_report.csv`、`quality_report.json` 和中间文件。批处理还会生成汇总报告。请在本地检查重叠、歌词对齐、首尾边界和低置信度音符。报告会记录路径，发布工具不包含这些内容。离线单元测试只验证可独立执行的转换和统计逻辑，不代表模型推理、音频分离或最终成品已经验收。
