from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

PITCH_UNITS_PER_SEMITONE = 13.75
DEFAULT_BPM = 120.0
DEFAULT_PREP_SECONDS = 2.0
DEFAULT_GRID = 8
DEFAULT_MIN_NOTE_SECONDS = 0.08
DEFAULT_RELEASE_GAP_SECONDS = 0.035
PITCH_ACTIVITY_CONFIDENCE = 0.2
PITCH_ACTIVITY_MAX_GAP_SECONDS = 0.25
PITCH_ACTIVITY_PADDING_SECONDS = 0.04
COMFORTABLE_PITCH_MIN = -137.5
COMFORTABLE_PITCH_MAX = 110.0


class ChartPipelineError(RuntimeError):
    pass


@dataclass
class TokenTiming:
    text: str
    start: float
    end: float
    confidence: float
    source: str
    flags: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class PitchTrack:
    times: Any
    midi: Any
    confidence: Any
    provider: str


@dataclass
class ChartNote:
    token: TokenTiming
    beat: float
    duration_beats: float
    pitch_start: float
    pitch_end: float
    midi_start: int
    midi_end: int
    pitch_confidence: float
    flags: list[str] = field(default_factory=list)

    @property
    def tmb(self) -> list[float]:
        delta = round(self.pitch_end - self.pitch_start, 5)
        return [
            round(self.beat, 5),
            round(self.duration_beats, 5),
            round(self.pitch_start, 5),
            delta,
            round(self.pitch_end, 5),
        ]


@dataclass
class ToolStatus:
    name: str
    available: bool
    detail: str = ""


def cjk_char(char: str) -> bool:
    code = ord(char)
    return (
        0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
    )


def latin_or_digit(char: str) -> bool:
    return char.isascii() and char.isalnum()


def split_latin_rough_syllables(text: str) -> list[str]:
    if len(text) <= 3:
        return [text]
    vowels = set("aeiouAEIOU")
    vowel_starts = [
        index
        for index, char in enumerate(text)
        if char in vowels and (index == 0 or text[index - 1] not in vowels)
    ]
    if len(vowel_starts) <= 1:
        return [text]
    pieces: list[str] = []
    start = 0
    for vowel_start in vowel_starts[1:]:
        split_at = max(start + 1, vowel_start - 1)
        pieces.append(text[start:split_at])
        start = split_at
    pieces.append(text[start:])
    return [piece for piece in pieces if piece]


def split_text_units(text: str) -> list[str]:
    units: list[str] = []
    buffer: list[str] = []

    def flush_buffer() -> None:
        if not buffer:
            return
        chunk = "".join(buffer)
        units.extend(split_latin_rough_syllables(chunk))
        buffer.clear()

    for char in text.strip():
        category = unicodedata.category(char)
        if category.startswith("P") or category.startswith("Z"):
            flush_buffer()
            continue
        if cjk_char(char):
            flush_buffer()
            units.append(char)
        elif latin_or_digit(char):
            buffer.append(char)
        else:
            flush_buffer()
            if not category.startswith("S"):
                units.append(char)
    flush_buffer()
    return units


def split_timed_token(token: TokenTiming) -> list[TokenTiming]:
    units = split_text_units(token.text)
    if not units:
        return []
    weights = [1.25 if unit.isascii() and len(unit) > 1 else 1.0 for unit in units]
    total = sum(weights)
    start = token.start
    out: list[TokenTiming] = []
    for unit, weight in zip(units, weights):
        end = token.start + token.duration * (sum(weights[: len(out) + 1]) / total)
        out.append(
            TokenTiming(
                text=unit,
                start=start,
                end=end,
                confidence=token.confidence,
                source=token.source,
                flags=token.flags + (["proportional_split"] if len(units) > 1 else []),
            )
        )
        start = end
    return out


def slugify(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")
    if slug:
        if re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", slug):
            return f"track_{slug}"
        return slug[:60]
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
    return f"track_{digest}"


def import_optional(module_name: str) -> Any:
    try:
        return __import__(module_name)
    except ImportError as exc:
        raise ChartPipelineError(f"Missing optional Python package: {module_name}") from exc


def ffmpeg_executable() -> str:
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        imageio_ffmpeg = import_optional("imageio_ffmpeg")
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ChartPipelineError as exc:
        raise ChartPipelineError("ffmpeg was not found and imageio-ffmpeg is not installed.") from exc


def ensure_ffmpeg_on_path() -> None:
    ffmpeg = Path(ffmpeg_executable()).resolve()
    ffmpeg_dir = str(ffmpeg.parent)
    path_entries = os.environ.get("PATH", "").split(os.pathsep)
    if ffmpeg_dir not in path_entries:
        os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")


def load_audio_array(audio_path: Path, sample_rate: int = 16000) -> Any:
    np = import_optional("numpy")
    cmd = [
        ffmpeg_executable(),
        "-nostdin",
        "-threads",
        "0",
        "-i",
        str(audio_path),
        "-f",
        "s16le",
        "-ac",
        "1",
        "-acodec",
        "pcm_s16le",
        "-ar",
        str(sample_rate),
        "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        message = proc.stderr.decode("utf-8", errors="replace").strip()
        raise ChartPipelineError(message or f"Failed to decode audio: {audio_path}")
    return np.frombuffer(proc.stdout, np.int16).flatten().astype(np.float32) / 32768.0


def run_command(args: Sequence[str], cwd: Path | None = None) -> None:
    proc = subprocess.run(
        list(args),
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout).strip()
        raise ChartPipelineError(message or f"Command failed: {' '.join(args)}")


def convert_audio_to_wav(
    source: Path,
    target: Path,
    start: float | None = None,
    duration: float | None = None,
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg_executable(), "-y", "-hide_banner", "-loglevel", "error"]
    if start is not None:
        cmd.extend(["-ss", f"{start:.6f}"])
    cmd.extend(["-i", str(source), "-map", "0:a:0"])
    if duration is not None:
        cmd.extend(["-t", f"{duration:.6f}"])
    cmd.extend(["-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(target)])
    run_command(cmd)


def export_song_ogg(source: Path, target: Path, clip_start: float, duration: float, prep_seconds: float) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    work_dir = target.parent / "_pipeline_audio"
    work_dir.mkdir(exist_ok=True)
    silence = work_dir / "prep_silence.wav"
    clip = work_dir / "song_clip.wav"
    concat_list = work_dir / "concat.txt"
    ffmpeg = ffmpeg_executable()

    if prep_seconds:
        run_command(
            [
                ffmpeg,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"anullsrc=r=44100:cl=stereo:d={prep_seconds:.9f}",
                "-c:a",
                "pcm_s16le",
                str(silence),
            ]
        )
    run_command(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{clip_start:.6f}",
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-t",
            f"{duration:.6f}",
            "-ac",
            "2",
            "-ar",
            "44100",
            "-filter:a",
            "volume=0.85",
            str(clip),
        ]
    )

    # The concat demuxer resolves entries relative to its list file.
    lines = ["file 'prep_silence.wav'"] if prep_seconds else []
    lines.append("file 'song_clip.wav'")
    concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")
    run_command(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "1",
            "-i",
            str(concat_list),
            "-vn",
            "-c:a",
            "libvorbis",
            "-q:a",
            "5",
            str(target),
        ]
    )


def audio_duration_seconds(path: Path) -> float:
    librosa = import_optional("librosa")
    y, sr = librosa.load(path, sr=None, mono=True)
    return float(len(y) / sr)


def estimate_tempo(path: Path, duration: float | None = 120.0) -> float:
    librosa = import_optional("librosa")
    np = import_optional("numpy")
    y, sr = librosa.load(path, sr=22050, mono=True, duration=duration)
    if len(y) == 0:
        return DEFAULT_BPM
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=512)
    tempo, _beats = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=512)
    value = float(np.atleast_1d(tempo)[0])
    if not math.isfinite(value) or value <= 0:
        return DEFAULT_BPM
    while value < 75:
        value *= 2
    while value > 180:
        value /= 2
    return round(value, 6)


def separate_vocals_demucs(audio_path: Path, work_dir: Path, force: bool = False) -> tuple[Path, ToolStatus]:
    stem = audio_path.stem
    expected = work_dir / "separated" / "htdemucs" / stem / "vocals.wav"
    if expected.exists() and not force:
        return expected, ToolStatus("demucs", True, "reused existing vocal stem")

    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        import_optional("demucs")
    except ChartPipelineError:
        return audio_path, ToolStatus("demucs", False, "demucs is not installed; using original mix as fallback")

    cmd = [
        sys.executable,
        "-m",
        "demucs",
        "--two-stems",
        "vocals",
        "-n",
        "htdemucs",
        "-o",
        str(work_dir / "separated"),
        str(audio_path),
    ]
    try:
        run_command(cmd)
    except ChartPipelineError as exc:
        return audio_path, ToolStatus("demucs", False, f"demucs failed; using original mix: {exc}")

    if not expected.exists():
        matches = list((work_dir / "separated").rglob("vocals.wav"))
        if matches:
            return matches[0], ToolStatus("demucs", True, "generated vocal stem")
        return audio_path, ToolStatus("demucs", False, "demucs finished but vocals.wav was not found")
    return expected, ToolStatus("demucs", True, "generated vocal stem")


def detect_first_vocal_start(vocal_path: Path, lead_in: float, max_scan_seconds: float = 180.0) -> float:
    librosa = import_optional("librosa")
    np = import_optional("numpy")
    y, sr = librosa.load(vocal_path, sr=22050, mono=True, duration=max_scan_seconds)
    if len(y) == 0:
        return 0.0
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=256)[0]
    times = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=256)
    threshold = max(float(np.percentile(rms, 82)), float(np.max(rms)) * 0.08, 0.003)
    active = rms > threshold
    start_index: int | None = None
    for index, is_active in enumerate(active):
        if not is_active:
            start_index = None
            continue
        if start_index is None:
            start_index = index
        if times[index] - times[start_index] >= 0.35:
            return max(0.0, float(times[start_index] - lead_in))
    return 0.0


def transcribe_faster_whisper(
    audio_path: Path,
    model_name: str,
    language: str | None,
) -> tuple[list[TokenTiming], ToolStatus]:
    try:
        faster_whisper = import_optional("faster_whisper")
    except ChartPipelineError:
        return [], ToolStatus("faster-whisper", False, "faster-whisper is not installed")

    model = faster_whisper.WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        str(audio_path),
        language=language,
        word_timestamps=True,
        vad_filter=True,
        beam_size=5,
    )
    tokens: list[TokenTiming] = []
    for segment in segments:
        words = getattr(segment, "words", None)
        if words:
            for word in words:
                raw = TokenTiming(
                    text=str(getattr(word, "word", "")).strip(),
                    start=float(getattr(word, "start", segment.start)),
                    end=float(getattr(word, "end", segment.end)),
                    confidence=float(getattr(word, "probability", 0.55) or 0.55),
                    source="faster_whisper_word",
                )
                tokens.extend(split_timed_token(raw))
        else:
            raw = TokenTiming(
                text=str(segment.text).strip(),
                start=float(segment.start),
                end=float(segment.end),
                confidence=0.45,
                source="faster_whisper_segment",
                flags=["segment_level_split"],
            )
            tokens.extend(split_timed_token(raw))

    detail = f"language={getattr(info, 'language', language)}, probability={getattr(info, 'language_probability', None)}"
    return normalize_tokens(tokens), ToolStatus("faster-whisper", True, detail)


def tokens_from_whisperx_alignment(aligned: dict[str, Any], language: str | None) -> list[TokenTiming]:
    tokens: list[TokenTiming] = []
    if language == "zh":
        for segment in aligned.get("segments", []):
            for item in segment.get("chars") or []:
                text = str(item.get("char", "")).strip()
                if not split_text_units(text):
                    continue
                start = item.get("start")
                end = item.get("end")
                if start is None or end is None:
                    continue
                score = item.get("score")
                tokens.append(
                    TokenTiming(
                        text=text,
                        start=float(start),
                        end=float(end),
                        confidence=float(score if score is not None else 0.55),
                        source="whisperx_char_align",
                    )
                )
        return normalize_tokens(tokens)

    for item in aligned.get("word_segments", []):
        text = str(item.get("word", "")).strip()
        start = item.get("start")
        end = item.get("end")
        if not text or start is None or end is None:
            continue
        score = item.get("score")
        token = TokenTiming(
            text=text,
            start=float(start),
            end=float(end),
            confidence=float(score if score is not None else 0.55),
            source="whisperx_word_align",
        )
        tokens.extend(split_timed_token(token))
    return normalize_tokens(tokens)


def transcribe_whisperx(
    audio_path: Path,
    model_name: str,
    language: str | None,
    batch_size: int,
) -> tuple[list[TokenTiming], ToolStatus]:
    ensure_ffmpeg_on_path()
    try:
        whisperx = import_optional("whisperx")
    except ChartPipelineError:
        return [], ToolStatus("whisperx", False, "whisperx is not installed")

    device = "cpu"
    try:
        model = whisperx.load_model(
            model_name,
            device,
            compute_type="int8",
            language=language,
            vad_method="silero",
        )
        audio = load_audio_array(audio_path)
        result = model.transcribe(audio, batch_size=batch_size, language=language)
        detected_language = result.get("language") or language or "zh"
        align_model, metadata = whisperx.load_align_model(detected_language, device)
        aligned = whisperx.align(
            result.get("segments", []),
            align_model,
            metadata,
            audio,
            device,
            return_char_alignments=True,
        )
    except Exception as exc:
        return [], ToolStatus("whisperx", False, f"whisperx failed: {exc}")

    tokens = tokens_from_whisperx_alignment(aligned, detected_language)
    detail = f"language={detected_language}, char_align={detected_language == 'zh'}"
    return tokens, ToolStatus("whisperx", True, detail)


def read_alignment_csv(path: Path) -> list[TokenTiming]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
    tokens: list[TokenTiming] = []
    for row in rows:
        text = row.get("text") or row.get("token") or row.get("lyric") or ""
        start = row.get("start") or row.get("original_start_s") or row.get("start_s")
        end = row.get("end") or row.get("original_end_s") or row.get("end_s")
        if not text.strip() or start is None or end is None:
            continue
        confidence = row.get("confidence") or row.get("align_confidence") or "0.8"
        source = row.get("source") or "alignment_csv"
        token = TokenTiming(text.strip(), float(start), float(end), float(confidence), source)
        tokens.extend(split_timed_token(token))
    return normalize_tokens(tokens)


def align_lyrics_with_mfa(
    audio_path: Path,
    lyrics_path: Path,
    work_dir: Path,
    dictionary_model: str,
    acoustic_model: str,
    jobs: int,
) -> tuple[list[TokenTiming], ToolStatus]:
    mfa = shutil.which("mfa")
    if not mfa:
        return [], ToolStatus("mfa", False, "mfa command was not found")
    corpus = work_dir / "mfa_corpus"
    output = work_dir / "mfa_output"
    corpus.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    wav = corpus / "track.wav"
    convert_audio_to_wav(audio_path, wav)
    text = lyrics_path.read_text(encoding="utf-8-sig")
    units = split_text_units(text)
    if not units:
        return [], ToolStatus("mfa", False, "lyrics file did not contain alignable text")
    (corpus / "track.lab").write_text(" ".join(units), encoding="utf-8")
    cmd = [
        mfa,
        "align",
        str(corpus),
        dictionary_model,
        acoustic_model,
        str(output),
        "--clean",
        "--overwrite",
        "-j",
        str(max(1, jobs)),
    ]
    try:
        run_command(cmd)
    except ChartPipelineError as exc:
        return [], ToolStatus("mfa", False, str(exc))
    textgrids = list(output.rglob("*.TextGrid"))
    if not textgrids:
        return [], ToolStatus("mfa", False, "MFA did not produce a TextGrid")
    return parse_textgrid_tokens(textgrids[0]), ToolStatus("mfa", True, f"parsed {textgrids[0]}")


def parse_textgrid_tokens(path: Path) -> list[TokenTiming]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    pattern = re.compile(
        r"xmin\s*=\s*(?P<start>[-0-9.]+)\s+"
        r"xmax\s*=\s*(?P<end>[-0-9.]+)\s+"
        r"text\s*=\s*\"(?P<text>[^\"]*)\"",
        re.MULTILINE,
    )
    tokens: list[TokenTiming] = []
    for match in pattern.finditer(text):
        token_text = match.group("text").strip()
        if not token_text:
            continue
        token = TokenTiming(
            text=token_text,
            start=float(match.group("start")),
            end=float(match.group("end")),
            confidence=0.78,
            source="mfa_textgrid",
        )
        tokens.extend(split_timed_token(token))
    return normalize_tokens(tokens)


def normalize_tokens(tokens: Iterable[TokenTiming]) -> list[TokenTiming]:
    cleaned = [
        token
        for token in tokens
        if token.text.strip() and math.isfinite(token.start) and math.isfinite(token.end) and token.end > token.start
    ]
    cleaned.sort(key=lambda token: (token.start, token.end, token.text))
    return cleaned


def pitch_track_pyin(vocal_path: Path) -> PitchTrack:
    librosa = import_optional("librosa")
    np = import_optional("numpy")
    y, sr = librosa.load(vocal_path, sr=22050, mono=True)
    try:
        scipy_signal = __import__("scipy.signal", fromlist=["butter", "sosfiltfilt"])
        sos = scipy_signal.butter(4, [85, 1500], btype="bandpass", fs=sr, output="sos")
        y = scipy_signal.sosfiltfilt(sos, y)
    except Exception:
        pass
    f0, _voiced, confidence = librosa.pyin(
        y,
        fmin=librosa.note_to_hz("A2"),
        fmax=librosa.note_to_hz("C5"),
        sr=sr,
        hop_length=256,
        frame_length=2048,
        boltzmann_parameter=2,
    )
    times = librosa.frames_to_time(np.arange(len(f0)), sr=sr, hop_length=256)
    midi = librosa.hz_to_midi(f0)
    return PitchTrack(times=times, midi=midi, confidence=confidence, provider="librosa_pyin")


def pitch_track_crepe(vocal_path: Path) -> PitchTrack:
    np = import_optional("numpy")
    librosa = import_optional("librosa")
    crepe = import_optional("crepe")
    wavfile = __import__("scipy.io.wavfile", fromlist=["read"])
    sr, audio = wavfile.read(str(vocal_path))
    if getattr(audio, "ndim", 1) > 1:
        audio = np.mean(audio, axis=1)
    audio = audio.astype("float32")
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak > 0:
        audio = audio / peak
    times, frequency, confidence, _activation = crepe.predict(
        audio,
        sr,
        step_size=10,
        viterbi=True,
        verbose=0,
    )
    midi = librosa.hz_to_midi(frequency)
    return PitchTrack(times=times, midi=midi, confidence=confidence, provider="crepe")


def load_pitch_track(vocal_path: Path, provider: str, tool_statuses: list[ToolStatus]) -> PitchTrack:
    if provider in {"auto", "crepe"}:
        try:
            track = pitch_track_crepe(vocal_path)
            tool_statuses.append(ToolStatus("pitch", True, track.provider))
            return track
        except Exception as exc:
            if provider == "crepe":
                raise ChartPipelineError(f"CREPE pitch tracking failed: {exc}") from exc
            tool_statuses.append(ToolStatus("crepe", False, f"CREPE unavailable, falling back to pYIN: {exc}"))
    track = pitch_track_pyin(vocal_path)
    tool_statuses.append(ToolStatus("pitch", True, track.provider))
    return track


def midi_to_pitch(midi: int) -> float:
    return round((midi - 60) * PITCH_UNITS_PER_SEMITONE, 5)


def pitch_for_token(token: TokenTiming, track: PitchTrack, previous_midi: int | None) -> tuple[int, int, float, list[str]]:
    np = import_optional("numpy")
    flags: list[str] = []
    if token.duration <= 0:
        midi = previous_midi if previous_midi is not None else 60
        return midi, midi, 0.0, ["zero_duration"]

    inset = min(0.05, token.duration * 0.2)
    start = token.start + inset
    end = token.end - inset
    if end <= start:
        start, end = token.start, token.end
    mask = (
        (track.times >= start)
        & (track.times <= end)
        & np.isfinite(track.midi)
        & np.isfinite(track.confidence)
        & (track.confidence >= 0.05)
    )
    if not bool(np.any(mask)):
        midi = previous_midi if previous_midi is not None else 60
        return midi, midi, 0.0, ["no_pitch"]

    values = track.midi[mask]
    confs = track.confidence[mask]
    median_midi = int(round(float(np.median(values))))
    first_mask = mask & (track.times <= start + (end - start) * 0.45)
    second_mask = mask & (track.times >= start + (end - start) * 0.55)
    midi_start = median_midi
    midi_end = median_midi
    if bool(np.any(first_mask)) and bool(np.any(second_mask)):
        first = int(round(float(np.median(track.midi[first_mask]))))
        second = int(round(float(np.median(track.midi[second_mask]))))
        if abs(second - first) >= 2 and token.duration >= 0.28:
            midi_start = first
            midi_end = second
            flags.append("slide")
    confidence = float(np.median(confs))
    if confidence < 0.2:
        flags.append("low_pitch_confidence")
    midi_start = choose_comfortable_octave(midi_start, previous_midi)
    midi_end = choose_comfortable_octave(midi_end, midi_start)
    return midi_start, midi_end, confidence, flags


def pitch_activity_runs(token: TokenTiming, track: PitchTrack) -> list[tuple[float, float]]:
    np = import_optional("numpy")
    mask = (
        (track.times >= token.start)
        & (track.times <= token.end)
        & np.isfinite(track.midi)
        & np.isfinite(track.confidence)
        & (track.confidence >= PITCH_ACTIVITY_CONFIDENCE)
    )
    if not bool(np.any(mask)):
        return []

    times = track.times[mask]
    gaps = np.diff(times)
    runs: list[tuple[float, float]] = []
    start_index = 0
    for break_index in np.where(gaps > PITCH_ACTIVITY_MAX_GAP_SECONDS)[0]:
        runs.append((float(times[start_index]), float(times[break_index])))
        start_index = int(break_index) + 1
    runs.append((float(times[start_index]), float(times[-1])))
    return runs


def trim_token_to_pitch_activity(
    token: TokenTiming,
    track: PitchTrack,
    min_note_seconds: float,
) -> TokenTiming:
    if token.duration < 0.45:
        return token

    runs = pitch_activity_runs(token, track)
    if not runs:
        return token

    voiced_start, voiced_end = max(runs, key=lambda item: item[1] - item[0])
    trimmed_start = max(token.start, voiced_start - PITCH_ACTIVITY_PADDING_SECONDS)
    trimmed_end = min(token.end, voiced_end + PITCH_ACTIVITY_PADDING_SECONDS)
    if trimmed_end - trimmed_start < min_note_seconds:
        center = (trimmed_start + trimmed_end) / 2
        half = min_note_seconds / 2
        trimmed_start = max(token.start, center - half)
        trimmed_end = min(token.end, center + half)

    removed_seconds = token.duration - (trimmed_end - trimmed_start)
    if removed_seconds < 0.18:
        return token

    flags = token.flags + ["trimmed_to_pitch_activity"]
    if len(runs) > 1:
        flags.append("pitch_activity_fragmented")
    return TokenTiming(
        text=token.text,
        start=trimmed_start,
        end=trimmed_end,
        confidence=token.confidence,
        source=token.source,
        flags=flags,
    )


def choose_comfortable_octave(midi: int, previous_midi: int | None) -> int:
    candidates = [midi + shift for shift in (-24, -12, 0, 12, 24)]
    candidates = [
        value
        for value in candidates
        if COMFORTABLE_PITCH_MIN <= midi_to_pitch(value) <= COMFORTABLE_PITCH_MAX
    ]
    if not candidates:
        return max(50, min(68, midi))
    if previous_midi is None:
        return min(candidates, key=lambda value: (abs(value - 58), abs(value - midi)))
    return min(candidates, key=lambda value: (abs(value - previous_midi), abs(value - 58)))


def quantize(value: float, grid: int) -> float:
    return round(value * grid) / grid


def seconds_to_beat(seconds: float, bpm: float, grid: int) -> float:
    return quantize(seconds * bpm / 60.0, grid)


def build_notes(
    tokens: Sequence[TokenTiming],
    pitch_track: PitchTrack,
    bpm: float,
    clip_start: float,
    clip_duration: float,
    prep_seconds: float,
    grid: int = DEFAULT_GRID,
    min_note_seconds: float = DEFAULT_MIN_NOTE_SECONDS,
    release_gap_seconds: float = DEFAULT_RELEASE_GAP_SECONDS,
) -> list[ChartNote]:
    clip_end = clip_start + clip_duration
    in_clip = [
        token
        for token in tokens
        if token.end > clip_start and token.start < clip_end and "punct" not in token.flags
    ]
    in_clip.sort(key=lambda token: (token.start, token.end))
    notes: list[ChartNote] = []
    previous_midi: int | None = None
    for index, raw_token in enumerate(in_clip):
        token = trim_token_to_pitch_activity(raw_token, pitch_track, min_note_seconds)
        start = max(token.start, clip_start)
        end = min(token.end, clip_end)
        next_start = clip_end
        if index + 1 < len(in_clip):
            next_start = min(max(in_clip[index + 1].start, clip_start), clip_end)
        available_seconds = max(min_note_seconds, min(end - start, next_start - start - release_gap_seconds))
        prepared_start = start - clip_start + prep_seconds
        beat = seconds_to_beat(prepared_start, bpm, grid)
        duration_beats = max(0.125, seconds_to_beat(available_seconds, bpm, grid))
        next_beat = seconds_to_beat(next_start - clip_start + prep_seconds, bpm, grid)
        if next_beat > beat:
            duration_beats = min(duration_beats, max(0.125, quantize(next_beat - beat - 0.125, grid)))
        midi_start, midi_end, pitch_confidence, pitch_flags = pitch_for_token(token, pitch_track, previous_midi)
        previous_midi = midi_end
        note_flags = list(token.flags) + pitch_flags
        if token.confidence < 0.45:
            note_flags.append("low_align_confidence")
        notes.append(
            ChartNote(
                token=token,
                beat=beat,
                duration_beats=duration_beats,
                pitch_start=midi_to_pitch(midi_start),
                pitch_end=midi_to_pitch(midi_end),
                midi_start=midi_start,
                midi_end=midi_end,
                pitch_confidence=pitch_confidence,
                flags=sorted(set(note_flags)),
            )
        )

    notes.sort(key=lambda note: (note.beat, note.duration_beats))
    cleaned: list[ChartNote] = []
    for note in notes:
        if cleaned and note.beat < cleaned[-1].beat + 0.125:
            continue
        if cleaned and cleaned[-1].beat + cleaned[-1].duration_beats > note.beat:
            cleaned[-1].duration_beats = max(0.125, quantize(note.beat - cleaned[-1].beat - 0.125, grid))
            cleaned[-1].flags.append("duration_clipped_to_avoid_overlap")
        cleaned.append(note)
    return cleaned


def merged_active_seconds(notes: Sequence[ChartNote], bpm: float, max_gap_seconds: float = 0.45) -> float:
    if not notes:
        return 0.0
    intervals = sorted(
        (
            note.beat * 60.0 / bpm,
            (note.beat + note.duration_beats) * 60.0 / bpm,
        )
        for note in notes
    )
    total = 0.0
    current_start, current_end = intervals[0]
    for start, end in intervals[1:]:
        if start - current_end <= max_gap_seconds:
            current_end = max(current_end, end)
        else:
            total += current_end - current_start
            current_start, current_end = start, end
    total += current_end - current_start
    return total


def validate_notes(notes: Sequence[ChartNote], endpoint: float, audio_beats: float) -> dict[str, Any]:
    overlaps = []
    jumps = []
    for previous, current in zip(notes, notes[1:]):
        previous_end = previous.beat + previous.duration_beats
        if previous_end > current.beat:
            overlaps.append([previous.beat, previous_end, current.beat])
        jumps.append(abs(current.pitch_start - previous.pitch_end))
    durations = [note.duration_beats for note in notes]
    pitches = [value for note in notes for value in (note.pitch_start, note.pitch_end)]
    return {
        "note_count": len(notes),
        "first_note_beat": notes[0].beat if notes else None,
        "last_note_end_beat": max((note.beat + note.duration_beats for note in notes), default=None),
        "pitch_min": min(pitches) if pitches else None,
        "pitch_max": max(pitches) if pitches else None,
        "max_jump_units": max(jumps) if jumps else 0.0,
        "large_jumps_units_ge_96_25": sum(1 for jump in jumps if jump >= 96.25),
        "short_notes_lt_0_25_beats": sum(1 for duration in durations if duration < 0.25),
        "overlap_count": len(overlaps),
        "overlaps": overlaps[:20],
        "endpoint_exceeds_audio": endpoint > audio_beats,
        "audio_beats": audio_beats,
    }


def quality_report(
    notes: Sequence[ChartNote],
    tokens: Sequence[TokenTiming],
    bpm: float,
    endpoint: float,
    audio_beats: float,
    tool_statuses: Sequence[ToolStatus],
) -> dict[str, Any]:
    checks = validate_notes(notes, endpoint, audio_beats)
    active_seconds = merged_active_seconds(notes, bpm)
    low_pitch = [note for note in notes if note.pitch_confidence < 0.2 or "no_pitch" in note.flags]
    low_align = [note for note in notes if note.token.confidence < 0.45]
    proportional = [note for note in notes if "proportional_split" in note.flags]
    trimmed = [note for note in notes if "trimmed_to_pitch_activity" in note.flags]
    low_confidence_count = len(set(id(note) for note in low_pitch + low_align))
    notes_per_active = len(notes) / active_seconds if active_seconds > 0 else 0.0
    reasons: list[str] = []

    if not notes:
        reasons.append("no playable notes were generated")
    core_tools = {"demucs", "faster-whisper", "whisperx", "mfa", "transcriber"}
    if any(not status.available and status.name in core_tools for status in tool_statuses):
        reasons.append("one or more core tools were unavailable or failed")
    if checks["overlap_count"]:
        reasons.append("generated notes overlap")
    if checks["endpoint_exceeds_audio"]:
        reasons.append("endpoint exceeds exported audio")
    if notes and notes_per_active < 1.5:
        reasons.append("note density is too low for syllable-level vocal charting")
    if notes and len(low_pitch) / len(notes) > 0.25:
        reasons.append("too many notes have low pitch confidence")
    if notes and low_confidence_count / len(notes) > 0.45:
        reasons.append("too many notes have low alignment or pitch confidence")
    if notes and len(proportional) / len(notes) > 0.15:
        reasons.append("too many notes use proportional text splits instead of true character alignment")
    if notes and len(trimmed) / len(notes) > 0.10:
        reasons.append("many notes were trimmed from overlong alignment spans")

    if not notes or checks["endpoint_exceeds_audio"] or checks["overlap_count"]:
        verdict = "not_recommended"
    elif reasons:
        verdict = "needs_review"
    else:
        verdict = "auto_generated"

    return {
        "verdict": verdict,
        "reasons": reasons,
        "token_count": len(tokens),
        "note_count": len(notes),
        "transcript_preview": "".join(token.text for token in tokens[:120]),
        "active_vocal_seconds": round(active_seconds, 3),
        "notes_per_active_vocal_second": round(notes_per_active, 3),
        "low_pitch_confidence_notes": len(low_pitch),
        "low_alignment_confidence_notes": len(low_align),
        "proportional_split_notes": len(proportional),
        "trimmed_to_pitch_activity_notes": len(trimmed),
        "low_confidence_rows": [
            {
                "index": index,
                "text": note.token.text,
                "original_start_s": round(note.token.start, 4),
                "original_end_s": round(note.token.end, 4),
                "align_confidence": round(note.token.confidence, 4),
                "pitch_confidence": round(note.pitch_confidence, 4),
                "flags": sorted(set(note.flags)),
            }
            for index, note in enumerate(notes, start=1)
            if (
                note.pitch_confidence < 0.2
                or note.token.confidence < 0.45
                or "no_pitch" in note.flags
                or "trimmed_to_pitch_activity" in note.flags
            )
        ][:100],
        "tools": [status.__dict__ for status in tool_statuses],
        "checks": checks,
    }


def write_align_report(path: Path, notes: Sequence[ChartNote], bpm: float, clip_start: float, prep_seconds: float) -> None:
    fieldnames = [
        "index",
        "text",
        "original_start_s",
        "original_end_s",
        "prepared_start_s",
        "beat",
        "duration_beats",
        "midi_start",
        "midi_end",
        "pitch_start_units",
        "pitch_end_units",
        "align_confidence",
        "pitch_confidence",
        "source",
        "flags",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for index, note in enumerate(notes, start=1):
            prepared_start = note.beat * 60.0 / bpm
            writer.writerow(
                {
                    "index": index,
                    "text": note.token.text,
                    "original_start_s": round(note.token.start, 4),
                    "original_end_s": round(note.token.end, 4),
                    "prepared_start_s": round(prepared_start, 4),
                    "beat": round(note.beat, 5),
                    "duration_beats": round(note.duration_beats, 5),
                    "midi_start": note.midi_start,
                    "midi_end": note.midi_end,
                    "pitch_start_units": round(note.pitch_start, 5),
                    "pitch_end_units": round(note.pitch_end, 5),
                    "align_confidence": round(note.token.confidence, 4),
                    "pitch_confidence": round(note.pitch_confidence, 4),
                    "source": note.token.source,
                    "flags": ";".join(sorted(set(note.flags))),
                }
            )


def write_bg_png(path: Path) -> None:
    try:
        from PIL import Image
    except ImportError as exc:
        raise ChartPipelineError("Pillow is required to create bg.png") from exc
    image = Image.new("RGB", (1920, 1080), (18, 18, 20))
    image.save(path, optimize=True)


def build_tmb(
    notes: Sequence[ChartNote],
    title: str,
    artist: str,
    tempo: float,
    endpoint: float,
    difficulty: int,
    track_ref: str,
    description: str,
) -> dict[str, Any]:
    return {
        "UNK1": 0,
        "audio_offset": 0.0,
        "author": artist,
        "charter": "trombone_chart_pipeline automatic draft",
        "bgdata": [],
        "description": description,
        "difficulty": difficulty,
        "endpoint": round(endpoint, 5),
        "genre": "",
        "improv_zones": [],
        "lyrics": [],
        "name": title,
        "note_color_end": [0.95, 0.78, 0.2],
        "note_color_start": [0.85, 0.18, 0.16],
        "notes": [note.tmb for note in notes],
        "savednotespacing": 190,
        "shortName": title[:24],
        "tempo": tempo,
        "timesig": 4,
        "trackRef": track_ref,
        "year": "",
        "color_events": [],
    }


def load_tokens(
    args: argparse.Namespace,
    work_dir: Path,
    vocal_path: Path,
    tool_statuses: list[ToolStatus],
) -> list[TokenTiming]:
    if args.alignment_csv:
        return read_alignment_csv(Path(args.alignment_csv))
    if args.lyrics_file and args.aligner == "mfa":
        tokens, status = align_lyrics_with_mfa(
            vocal_path,
            Path(args.lyrics_file),
            work_dir,
            args.mfa_dictionary,
            args.mfa_acoustic_model,
            args.jobs,
        )
        tool_statuses.append(status)
        if tokens:
            return tokens
    if args.transcriber == "none":
        tool_statuses.append(ToolStatus("transcriber", False, "transcriber disabled"))
        return []
    if args.transcriber == "whisperx":
        tokens, status = transcribe_whisperx(vocal_path, args.asr_model, args.language, args.batch_size)
        tool_statuses.append(status)
        return tokens
    tokens, status = transcribe_faster_whisper(vocal_path, args.asr_model, args.language)
    tool_statuses.append(status)
    return tokens


def generate(args: argparse.Namespace) -> dict[str, Any]:
    audio = Path(args.audio).resolve()
    if not audio.is_file():
        raise ChartPipelineError(f"Audio file not found: {audio}")
    for key in ("bpm", "duration", "clip_start", "vocal_lead_in", "prep_seconds"):
        value = getattr(args, key)
        if value is not None and (not math.isfinite(value) or value < 0):
            raise ChartPipelineError(f"--{key.replace('_', '-')} must be finite and non-negative.")
    if args.bpm and not 1 <= args.bpm <= 3000:
        raise ChartPipelineError("BPM must be 1–3000, or zero for automatic detection.")
    if args.prep_seconds > 86400:
        raise ChartPipelineError("Preparation time exceeds the playable timeline.")

    title = args.title or audio.stem
    artist = args.artist or ""
    out_dir = Path(args.out_dir or (audio.parent / f"{slugify(title)}_auto_chart")).resolve()
    work_dir = Path(args.work_dir or (out_dir / "_work")).resolve()
    inputs = [audio, *(Path(p).resolve() for p in (args.vocal_stem, args.alignment_csv, args.lyrics_file) if p)]
    outputs = ("song.ogg", "song.tmb", "bg.png", "align_report.csv", "quality_report.json",
               "_pipeline_audio/prep_silence.wav", "_pipeline_audio/song_clip.wav", "_pipeline_audio/concat.txt")
    for path in inputs:
        if not path.is_file():
            raise ChartPipelineError(f"Input file not found: {path}")
        if any((out_dir / name).exists() and path.samefile(out_dir / name) for name in outputs):
            raise ChartPipelineError(f"Output would overwrite an input: {path}")
    source_duration = audio_duration_seconds(audio)
    clip_start = args.clip_start or 0.0
    if not math.isfinite(source_duration) or source_duration <= 0:
        raise ChartPipelineError("Audio has no valid duration.")
    if not args.auto_start_vocals and clip_start >= source_duration:
        raise ChartPipelineError("Clip starts outside the audio.")
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    tool_statuses: list[ToolStatus] = []
    vocal_path = Path(args.vocal_stem).resolve() if args.vocal_stem else None
    if vocal_path and vocal_path.exists():
        tool_statuses.append(ToolStatus("vocal_stem", True, "using user supplied vocal stem"))
    else:
        vocal_path, status = separate_vocals_demucs(audio, work_dir, force=args.force)
        tool_statuses.append(status)

    if args.auto_start_vocals:
        clip_start = detect_first_vocal_start(vocal_path, args.vocal_lead_in)
    if not 0 <= clip_start < source_duration:
        raise ChartPipelineError("Clip starts outside the audio.")
    duration = min(args.duration or source_duration, source_duration - clip_start)

    tempo = args.bpm if args.bpm else estimate_tempo(audio)
    prep_seconds = args.prep_seconds
    prepared_audio_seconds = prep_seconds + duration
    if not 1 <= tempo <= 3000 or prepared_audio_seconds > 86400:
        raise ChartPipelineError("Invalid tempo or clip exceeds the playable timeline.")
    endpoint = seconds_to_beat(prepared_audio_seconds, tempo, DEFAULT_GRID)
    audio_beats = prepared_audio_seconds * tempo / 60.0

    tokens = load_tokens(args, work_dir, vocal_path, tool_statuses)
    if not tokens:
        details = " / ".join(s.detail for s in tool_statuses if not s.available)
        raise ChartPipelineError(f"No aligned tokens. Check the alignment input or transcription. {details}")
    pitch_track = load_pitch_track(vocal_path, args.pitch_provider, tool_statuses)
    notes = build_notes(tokens, pitch_track, tempo, clip_start, duration, prep_seconds)

    if not notes:
        raise ChartPipelineError("No playable notes in the selected audio interval.")
    export_song_ogg(audio, out_dir / "song.ogg", clip_start, duration, prep_seconds)
    write_bg_png(out_dir / "bg.png")
    description = (
        f"Automatic vocal draft. Source range {clip_start:.3f}s-"
        f"{clip_start + duration:.3f}s. Review low-confidence rows before treating as final."
    )
    tmb = build_tmb(notes, title, artist, tempo, endpoint, args.difficulty,
                    getattr(args, "track_ref", slugify(title)), description)
    (out_dir / "song.tmb").write_text(json.dumps(tmb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_align_report(out_dir / "align_report.csv", notes, tempo, clip_start, prep_seconds)
    report = quality_report(notes, tokens, tempo, endpoint, audio_beats, tool_statuses)
    report.update(
        {
            "title": title,
            "artist": artist,
            "source_audio": str(audio),
            "output_dir": str(out_dir),
            "vocal_stem": str(vocal_path),
            "clip_original_range_seconds": [round(clip_start, 4), round(clip_start + duration, 4)],
            "bpm": tempo,
            "prep_seconds": prep_seconds,
            "endpoint_beats": endpoint,
            "prepared_audio_seconds": prepared_audio_seconds,
        }
    )
    (out_dir / "quality_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report


def audio_files(input_dir: Path, recursive: bool) -> list[Path]:
    suffixes = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac"}
    iterator = input_dir.rglob("*") if recursive else input_dir.glob("*")
    return sorted(path for path in iterator if path.is_file() and path.suffix.lower() in suffixes)


def batch(args: argparse.Namespace) -> dict[str, Any]:
    input_dir = Path(args.input_dir).resolve()
    if not input_dir.is_dir():
        raise ChartPipelineError(f"Input directory not found: {input_dir}")
    out_root = Path(args.out_root).resolve()
    if input_dir == out_root:
        raise ChartPipelineError("Choose a separate output directory for batch generation.")
    out_root.mkdir(parents=True, exist_ok=True)
    results = []
    sources = [audio for audio in audio_files(input_dir, args.recursive)
               if not (out_root.is_relative_to(input_dir) and audio.resolve().is_relative_to(out_root))]
    names = Counter(slugify(audio.stem) for audio in sources)
    used = set()
    for audio in sources:
        title = audio.stem
        ref = slugify(title)
        if names[ref] > 1:
            relative = audio.relative_to(input_dir).as_posix()
            suffix = hashlib.sha256(relative.encode("utf-8")).hexdigest()[:12]
            ref = f"{ref[:47]}_{suffix}"
            if ref in names:
                raise ChartPipelineError(f"Conflicting output name: {ref}")
        if ref in used:
            raise ChartPipelineError(f"Conflicting output name: {ref}")
        used.add(ref)
        out_dir = out_root / ref
        item_args = argparse.Namespace(
            audio=str(audio),
            track_ref=ref,
            title=title,
            artist=args.artist,
            out_dir=str(out_dir),
            work_dir="",
            vocal_stem="",
            alignment_csv="",
            lyrics_file="",
            aligner="mfa",
            transcriber=args.transcriber,
            asr_model=args.asr_model,
            batch_size=args.batch_size,
            language=args.language,
            mfa_dictionary=args.mfa_dictionary,
            mfa_acoustic_model=args.mfa_acoustic_model,
            jobs=args.jobs,
            bpm=args.bpm,
            duration=args.duration,
            clip_start=args.clip_start,
            auto_start_vocals=args.auto_start_vocals,
            vocal_lead_in=args.vocal_lead_in,
            prep_seconds=args.prep_seconds,
            difficulty=args.difficulty,
            pitch_provider=args.pitch_provider,
            force=args.force,
        )
        try:
            report = generate(item_args)
            results.append({"audio": str(audio), "ok": True, "report": report})
        except (ChartPipelineError, OSError, ValueError, csv.Error) as exc:
            results.append({"audio": str(audio), "ok": False, "error": str(exc)})
    batch_report = {"input_dir": str(input_dir), "out_root": str(out_root), "results": results}
    (out_root / "batch_report.json").write_text(
        json.dumps(batch_report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return batch_report


def add_generate_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--audio", required=True, help="Source audio file.")
    parser.add_argument("--title", default="", help="Chart title.")
    parser.add_argument("--artist", default="", help="Artist name.")
    parser.add_argument("--out-dir", default="", help="Output track directory.")
    parser.add_argument("--work-dir", default="", help="Intermediate files directory.")
    parser.add_argument("--vocal-stem", default="", help="Use an existing vocal stem instead of Demucs.")
    parser.add_argument("--alignment-csv", default="", help="Use existing token alignment CSV.")
    parser.add_argument("--lyrics-file", default="", help="Known lyrics text for MFA alignment.")
    parser.add_argument("--aligner", choices=["mfa", "none"], default="mfa")
    parser.add_argument("--transcriber", choices=["whisperx", "faster-whisper", "none"], default="whisperx")
    parser.add_argument("--asr-model", default="small", help="Whisper/faster-whisper model name.")
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--language", default="zh", help="ASR language code; use empty string for auto.")
    parser.add_argument("--mfa-dictionary", default="mandarin_mfa")
    parser.add_argument("--mfa-acoustic-model", default="mandarin_mfa")
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    parser.add_argument("--bpm", type=float, default=0.0)
    parser.add_argument("--duration", type=float, default=0.0)
    parser.add_argument("--clip-start", type=float, default=None)
    parser.add_argument("--auto-start-vocals", action="store_true")
    parser.add_argument("--vocal-lead-in", type=float, default=2.0)
    parser.add_argument("--prep-seconds", type=float, default=DEFAULT_PREP_SECONDS)
    parser.add_argument("--difficulty", type=int, default=6)
    parser.add_argument("--pitch-provider", choices=["auto", "pyin", "crepe"], default="auto")
    parser.add_argument("--force", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate draft Trombone Champ custom charts from audio.")
    subparsers = parser.add_subparsers(dest="command")
    generate_parser = subparsers.add_parser("generate", help="Generate one draft chart.")
    add_generate_args(generate_parser)
    batch_parser = subparsers.add_parser("batch", help="Generate draft charts for audio files in a directory.")
    batch_parser.add_argument("--input-dir", required=True)
    batch_parser.add_argument("--out-root", required=True)
    batch_parser.add_argument("--recursive", action="store_true")
    batch_parser.add_argument("--artist", default="")
    batch_parser.add_argument("--transcriber", choices=["whisperx", "faster-whisper", "none"], default="whisperx")
    batch_parser.add_argument("--asr-model", default="small")
    batch_parser.add_argument("--batch-size", type=int, default=4)
    batch_parser.add_argument("--language", default="zh")
    batch_parser.add_argument("--mfa-dictionary", default="mandarin_mfa")
    batch_parser.add_argument("--mfa-acoustic-model", default="mandarin_mfa")
    batch_parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    batch_parser.add_argument("--bpm", type=float, default=0.0)
    batch_parser.add_argument("--duration", type=float, default=0.0)
    batch_parser.add_argument("--clip-start", type=float, default=None)
    batch_parser.add_argument("--auto-start-vocals", action="store_true")
    batch_parser.add_argument("--vocal-lead-in", type=float, default=2.0)
    batch_parser.add_argument("--prep-seconds", type=float, default=DEFAULT_PREP_SECONDS)
    batch_parser.add_argument("--difficulty", type=int, default=6)
    batch_parser.add_argument("--pitch-provider", choices=["auto", "pyin", "crepe"], default="auto")
    batch_parser.add_argument("--force", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command not in {"generate", "batch"}:
        parser.print_help()
        return 2
    if args.language == "":
        args.language = None
    try:
        report = generate(args) if args.command == "generate" else batch(args)
    except (ChartPipelineError, OSError, ValueError, csv.Error) as exc:
        print(f"[failed] {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(args.command == "batch" and any(not row["ok"] for row in report["results"]))


if __name__ == "__main__":
    raise SystemExit(main())
