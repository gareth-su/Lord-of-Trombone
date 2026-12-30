"""Frame-synchronous external mouse and key playback for local custom songs."""

from __future__ import annotations

import csv
import math
import os
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from lord_of_trombone.core.session import EVENT_ENV, publish
from lord_of_trombone.platform.live import Frame, Game, LiveError, Performance, Session, UnsupportedPlay


@dataclass(frozen=True, slots=True)
class Action:
    pitch: float
    blow: bool
    target: float
    dt: float


class Conductor:
    """Plan the next game input. Pitch and blowing are sampled one frame apart."""

    def __init__(self, music: Performance):
        self.music = music
        self.previous_time = None
        self.steps = deque(maxlen=25)
        self.step = music.scroll_rate / 120
        self.estimate = None
        self.previous_pitch = 0.0
        self.last_blow = False
        self.pending_edge = False
        self.delayed_edges = deque(maxlen=40)
        self.max_slope = max(abs(n.change) / (n.end - n.start) for n in music.notes)
        # Leaps of five semitones or more can use up the full four-frame
        # smoothing window. A missed mouse poll then costs the next attack.
        self.shortest_leap_rest = min(
            (b.start - a.end for a, b in zip(music.notes, music.notes[1:])
             if not b.joined and abs(b.pitch - a.final) >= 5 * 13.75),
            default=math.inf,
        )
        self.prepared_for = -1
        self.released_for = -1
        self.waiting_for_release = False
        self.breath_until = -1.0
        self.smooth = 0.7 - 0.0066 * music.smoothing if music.smoothing else 1.0
        # One held slide can consist of many tiny segments. Plan breaths
        # against the next real rest, not the next segment boundary.
        self.group_end = [n.end for n in music.notes]
        for i in range(len(music.notes) - 2, -1, -1):
            if music.notes[i + 1].joined:
                self.group_end[i] = max(self.group_end[i], self.group_end[i + 1])

    def alpha(self, step: float) -> float:
        if not self.music.smoothing:
            return 1.0
        return self.smooth * min(1.0, 100 * step / self.music.scroll_rate)

    def dispatch_delay(self) -> float:
        """Avoid the polling boundary on charts with steep slides or tight leaps."""
        seconds = self.step / self.music.scroll_rate
        demanding = self.max_slope * self.step > 7 or self.shortest_leap_rest <= 4 * self.step
        if self.music.smoothing and demanding and 0.006 <= seconds <= 0.011:
            return min(0.003, seconds / 3)
        return 0.0

    def advance(self, frame: Frame) -> Action:
        t = frame.at
        if self.previous_time is not None:
            elapsed = t - self.previous_time
            if self.pending_edge and 0.5 * self.step <= elapsed <= 1.6 * self.step:
                self.delayed_edges.append(frame.button != self.last_blow)
            if 0.001 < elapsed / self.music.scroll_rate < 0.050:
                self.steps.append(elapsed)
                self.step = median(self.steps)
            if self.estimate is not None:
                duration = elapsed if 0.5 * self.step <= elapsed <= 1.6 * self.step else self.step
                self.estimate += self.alpha(duration) * (self.previous_pitch - self.estimate)
        self.previous_time = t
        dt = self.step
        i = frame.index - self.music.first_index
        notes = self.music.notes
        n = notes[i]
        following = notes[i + 1] if i + 1 < len(notes) else None
        # A released frame between articulated notes is mandatory, even when
        # both notes use the same pitch. Adjacent slide segments stay connected.
        lead = max(0.026 * self.music.scroll_rate, dt * 3.3)
        # The game's two-second audio resync can advance or repeat up to
        # several scoring frames at once. Arm before the next audio block
        # and keep a prepared attack latched even if the clock steps back.
        near_sync = 0 <= 2 - frame.resync_timer <= max(0.032, lead / self.music.scroll_rate)
        attack_lead = lead + (0.026 * self.music.scroll_rate if near_sync else 0)
        hold = frame.active or n.connected or self.prepared_for == i or t + attack_lead >= n.start
        # When there is room to release in the rest, wait for an actual
        # index change during resync. Otherwise a backward jump can put the
        # cursor on the next pitch while the old note is still being scored.
        wait_for_end = near_sync and following is not None and following.start - n.end >= lead + 2 * dt
        # A short repeated attack after a longer note can afford to take its
        # key-up frame from the tail. Never advance a leap this way: it needs
        # the intervening frames for the cursor to reach the new pitch.
        short_repeat = (following is not None and not following.connected
                        and following.start - n.end < 3 * dt
                        and n.end - n.start >= 16 * dt
                        and self.group_end[i + 1] - following.start < 16 * dt
                        and abs(following.pitch - n.final) <= 13.75)
        release_lead = (2.55 if short_repeat else 1.55) * dt
        # Release just before the end: the game scores the previous frame's
        # sound. This leaves room for a new attack even across a 20 ms gap.
        if (frame.active and following and not following.connected and not wait_for_end
                and t + release_lead >= n.end):
            if self.released_for < i + 1:
                self.released_for = i + 1
                self.waiting_for_release = True
                hold = False
            else:
                hold = short_repeat and t + lead >= following.start
        elif i and not n.connected and i > self.released_for:
            self.released_for = i
            self.waiting_for_release = True
            hold = False
        # A key-up and the next key-down can otherwise land in the same
        # Unity input poll. Only reattack after seeing the released button.
        if self.waiting_for_release:
            self.waiting_for_release = frame.button
            if self.waiting_for_release:
                hold = False
        if (frame.active and frame.breath >= 0.92 and t > self.breath_until
                and self.group_end[i] - t > 0.25 * self.music.scroll_rate):
            self.breath_until = t + 0.060 * self.music.scroll_rate
        if t < self.breath_until:
            hold = False
        if hold and not frame.active:
            self.prepared_for = i
        self.pending_edge = hold != self.last_blow and hold != frame.button
        self.last_blow = hold

        # Wait for a confirmed boundary whenever the rest leaves at least
        # four frames to settle. A tiny error in our frame forecast can
        # otherwise move the cursor on the last sample of a two-frame note.
        # Only tight transitions and nested notes need advance positioning.
        next_t = t + dt
        passed = (frame.active and t + 0.96 * dt > n.end) or (n.overlap and t > n.end)
        anticipate = following is not None and following.start - next_t < 4 * dt
        aim = following if anticipate and passed and not wait_for_end else n
        target = aim.target(next_t)
        # Measure how often input takes a second frame. Only use the full
        # extra frame on a steep slide after a stable run of delayed edges.
        # For mixed latency limit compensation to half a semitone.
        extra_frame = False
        if aim.change and self.music.smoothing and len(self.delayed_edges) >= 8:
            travel = abs(aim.change) * dt / (aim.end - aim.start)
            if travel > 3:
                lag = sum(self.delayed_edges) / len(self.delayed_edges)
                if self.dispatch_delay() and len(self.delayed_edges) >= 12 and lag >= 0.95:
                    extra_frame = True
                    target = aim.target(next_t + dt)
                else:
                    advance = min(0.5, lag) * min(1.0, (travel - 3) / 4)
                    delta = aim.target(next_t + dt * advance) - target
                    target += max(-6.875, min(6.875, delta))
        if self.estimate is None:
            self.estimate = target
        # Invert several smoothing steps during a rest. A one-frame impulse
        # may be missed or sampled twice by Unity. Spread it over the spare
        # frames up to the attack. Slides still update every frame.
        steps = max(1, min(4, math.ceil((aim.start - t) / dt) - int(extra_frame)))
        gain = 1 - (1 - self.alpha(dt)) ** steps
        pitch = self.estimate + (target - self.estimate) / max(0.01, gain)
        self.previous_pitch = max(-180.0, min(180.0, pitch))
        return Action(self.previous_pitch, hold, target, dt)


def mouse_point(music: Performance, rect: tuple[int, int, int, int], pitch: float) -> tuple[int, int]:
    left, top, width, height = rect
    fraction = pitch / (350 * 1.3 * (0.8 + 0.2 * music.sensitivity))
    if music.direction in (0, 3):
        fraction *= -1
    if music.direction in (0, 1):
        return left + width // 2, top + round((0.5 - fraction) * height) - 1
    return left + round((0.5 + fraction) * width), top + height // 2


def wait_for_session(game: Game, check, timeout: float) -> tuple[Session, Performance]:
    deadline = time.perf_counter() + timeout
    last_error = None
    while time.perf_counter() < deadline:
        check()
        for session in game.candidates(check):
            try:
                first = session.frame()
                if first.ended or first.paused:
                    continue
                music = session.load()
                if first.index > music.first_index or (first.index == music.first_index and first.active):
                    last_error = "本局首音已经过去，请重试。"
                    continue
            except UnsupportedPlay:
                raise
            except LiveError as exc:
                last_error = str(exc)
                continue
            return session, music
        time.sleep(0.12)
    raise LiveError(last_error or "没有找到新开局的谱面。请在游戏中选好自定义曲并开始。")


def _report(frame: Frame, total: int) -> str:
    a, b, c, d, f = frame.grades
    return (f"判定 {sum(frame.grades)}/{total}，完美 {a}，优秀 {b}，不错 {c}，还行 {d}，差劲 {f}，"
            f"最高连击 {frame.combo}，得分 {frame.score:,}。")


def _report_misses(previous: Frame | None, frame: Frame) -> None:
    if previous is None or frame.grades == previous.grades:
        return
    changes = [f"{label} ×{new - old}" for label, old, new in
               zip(("优秀", "不错", "还行", "差劲"), previous.grades[1:], frame.grades[1:]) if new > old]
    if changes:
        minutes, seconds = divmod(round(max(0.0, frame.at), 3), 60)
        print(f"曲内 {int(minutes)}:{seconds:06.3f}，截至第 {sum(frame.grades)} 组，"
              f"新增{'、'.join(changes)}。", flush=True)


def _save_trace(trace: list, path: Path) -> None:
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["wall", *Frame.__slots__, *Action.__slots__, "x", "y"])
        for wall, frame, action, point in trace:
            inputs = [getattr(action, k) for k in Action.__slots__] if action else [None] * len(Action.__slots__)
            writer.writerow([wall, *(getattr(frame, k) for k in Frame.__slots__),
                             *inputs, *(point or (None, None))])


def _check_continuity(frame: Frame, previous: Frame | None) -> None:
    if frame.paused:
        raise LiveError("游戏已暂停，演奏已停止。")
    if previous is not None and (frame.index < previous.index or frame.at < previous.at - 0.2):
        raise LiveError("本局已重置，已停止。")


def perform(game, session, music, controls, check, *, trace_path: Path | None = None) -> Frame:
    if music.mouse_disabled and controls.input_mode != "space":
        raise LiveError("游戏已禁用鼠标吹奏，请改用空格键。")
    conductor = Conductor(music)
    rect = game.rectangle()
    groups = music.groups
    waiting_for_intro = bool(music.first_index)
    intro_grades = (0, 0, 0, 0, 0)
    if waiting_for_intro:
        print(f"检测到 {music.first_index} 条完全早于歌曲起点的记录。"
              "仅演奏有效音符，结算保留游戏的全部判定。", flush=True)
    print(f"已读取本局 {music.bpm:g} BPM，{len(music.notes)} 段 / {groups} 组，"
          f"首音 {music.notes[0].start:.4f} 秒，灵敏度 {music.sensitivity:.3f}，"
          f"平滑 {music.smoothing:g}，画面 {rect[2]}×{rect[3]}。", flush=True)
    panel = os.environ.get(EVENT_ENV) == "1"
    last_note = max(note.end for note in music.notes) if panel else None
    publish(music, groups, last=last_note)
    trace = []
    previous = None
    started = last_change = last_geometry = time.perf_counter()
    first_attack = False
    next_report = 50
    last_update = started - .5
    try:
        while True:
            check()
            now = time.perf_counter()
            frame = session.frame()
            _check_continuity(frame, previous)
            if frame.ended or frame.index >= music.end_index:
                controls.release()
                if trace_path:
                    trace.append((now - started, frame, None, None))
                _report_misses(previous, frame)
                print(_report(frame, groups), flush=True)
                publish(music, groups, frame, last=last_note)
                if sum(frame.grades) != groups and frame.index >= music.end_index:
                    raise LiveError(f"游戏实际判定 {sum(frame.grades)} 组，与预期 {groups} 组不符，请核对结算。")
                if sum(frame.grades) != groups or waiting_for_intro:
                    raise LiveError("本局在全部判定完成前结束，请检查谱面时长和曲目设置。")
                if not first_attack:
                    raise LiveError("未能赶上首音，无法确认本次演奏。")
                if (not 0 <= frame.combo <= groups or not 0 <= frame.score <= 2**31 - 1
                        or any(count < start for count, start in zip(frame.grades, intro_grades))):
                    raise LiveError("本局得分、连击或判定数据异常，请在游戏中核对结算。")
                if sum(intro_grades):
                    print(f"有效谱面完美 {frame.grades[0] - intro_grades[0]}/{music.groups}，"
                          f"起点前另有 {sum(intro_grades)} 组判定，均计入下方总成绩。", flush=True)
                result = "全曲完美" if frame.grades[0] == groups else "演奏结束"
                print(f"{result} · 完美 {frame.grades[0]}/{groups} · {frame.score:,} 分", flush=True)
                publish(music, groups, frame, complete=True, last=last_note)
                return frame
            if now - last_geometry >= 0.25:
                if game.rectangle() != rect:
                    raise LiveError("画面尺寸或位置已变化，请重新开始。")
                last_geometry = now
            if previous is not None and frame.at == previous.at and frame.ready == previous.ready:
                if now - last_change > (1.0 if frame.ready and frame.audio > 0 else 15.0):
                    raise LiveError("游戏时钟未推进，已停止。请确认已进入演奏画面。")
                time.sleep(0.001 if not frame.ready else 0.00065)
                continue
            # Track movement occurs early in Update. Wait briefly for that
            # frame's note, button and rating fields to finish updating.
            time.sleep(0.00012)
            frame = session.frame()
            _check_continuity(frame, previous)
            if frame.ended or frame.index >= music.end_index:
                continue
            _report_misses(previous, frame)
            last_change = now
            previous = frame
            if waiting_for_intro:
                if frame.index < music.first_index:
                    continue
                intro_grades = frame.grades
                groups += sum(intro_grades)
                if sum(intro_grades):
                    print("有效首音前已有游戏判定。" + _report(frame, groups), flush=True)
                    publish(music, groups, frame, last=last_note)
                waiting_for_intro = False
            if not first_attack and (frame.active or frame.index > music.first_index):
                raise LiveError("未能赶上首音，已停止。请从选歌界面重新开始。")
            if frame.at < music.notes[0].start - 0.65:
                if panel and now - last_update >= .5:
                    publish(music, groups, frame, last=last_note)
                    last_update = now
                continue
            action = conductor.advance(frame)
            point = mouse_point(music, rect, action.pitch)
            delay = conductor.dispatch_delay()
            if delay:
                time.sleep(delay)
            check()
            controls.set_cursor_pos(*point)
            if action.blow:
                controls.press()
                if not first_attack:
                    first_attack = True
                    print(f"首音准备提前 {(music.notes[0].start - frame.at)*1000:.1f} ms，"
                          f"帧间隔 {action.dt * 1000:.2f} ms。", flush=True)
            else:
                controls.release()
            if trace_path:
                trace.append((now - started, frame, action, point))
            count = sum(frame.grades)
            if count >= next_report:
                print(_report(frame, groups), flush=True)
                next_report += 50
            # Report the measured clock during rests too. Send only after dispatch.
            if panel and now - last_update >= .5:
                publish(music, groups, frame, last=last_note)
                last_update = now
    finally:
        controls.release()
        if trace_path:
            _save_trace(trace, trace_path)


def follow(controls, installation=None, *, expected=None, start=True, timeout=30.0,
           trace_path: Path | None = None) -> Frame:
    if trace_path and (trace_path.exists() or not trace_path.parent.is_dir()):
        raise LiveError("请为逐帧记录指定未占用的新文件名。")
    with Game(installation) as game:
        game.claim_player()
        game.focus()

        def check():
            if controls.is_key_down(0x1B):
                raise KeyboardInterrupt
            game.check_window()

        check()
        if start:
            controls.tap_key(0x0D)
        print("等待游戏加载本局谱面。按 ESC 停止，切出游戏自动停止。", flush=True)
        session, music = wait_for_session(game, check, timeout)
        if expected is not None:
            music.check_chart(expected)
        return perform(game, session, music, controls, check, trace_path=trace_path)
