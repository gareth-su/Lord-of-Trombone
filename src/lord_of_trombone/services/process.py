"""One short-lived command at a time, with a private stop pipe and bounded UTF-8 buffering."""

from __future__ import annotations

import json
import sys
from enum import Enum

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from lord_of_trombone.core import cli as helper
from lord_of_trombone.core.session import EVENT_ENV, PREFIX, Progress
from lord_of_trombone.library import paths as locations
from lord_of_trombone.resources import ROOT as BASE

SCRIPT = BASE / "src" / "cli.py"


class Job(Enum):
    PLAY = "自动演奏"
    WAIT = "等待下一局"
    SCAN = "扫描曲库"
    LAUNCH = "启动游戏"
    CHECK = "检查游戏"
    TEST = "离线自检"

    @property
    def live(self):
        return self in (Job.PLAY, Job.WAIT)


class Command(QObject):
    line = Signal(str)
    progress = Signal(object)
    directories = Signal(object)
    finished = Signal(object, int, bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.folders = {}
        self.job = None
        self.process = None
        self.stopping = False
        self.buffer = bytearray()
        self.discard_report = False
        self.binding = None
        self.watchdog = QTimer(self, singleShot=True)
        self.watchdog.timeout.connect(self.force_stop)

    def run(self, job, arguments, *, binding=None):
        if self.job is not None:
            return False
        self.job, self.binding = job, binding
        self.buffer.clear()
        self.discard_report = False
        self.stopping = False
        proc = self.process = QProcess(self)
        proc.setWorkingDirectory(str(BASE))
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONDONTWRITEBYTECODE", "1")
        env.remove(locations.ENV)
        if job != Job.TEST:
            env.insert(locations.ENV, json.dumps(self.folders, ensure_ascii=False))
        env.remove(EVENT_ENV)
        env.remove("TROMBONE_PANEL_CONTROL")
        if job.live:
            env.insert(EVENT_ENV, "1")
        if job.live or job == Job.SCAN:
            env.insert("TROMBONE_PANEL_CONTROL", "1")
        if getattr(sys, "frozen", False):
            env.insert("SLIDEPILOT_WORKER", "1")
            command = ["--self-test"] if job == Job.TEST else arguments[1:]
            args = ["--worker", *command]
        else:
            args = ["-B", "-u", *arguments]
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(self.read_output)
        proc.finished.connect(self._exit)
        proc.errorOccurred.connect(self._error)
        self.line.emit(f"› {job.value}")
        proc.start(sys.executable, args)
        return True

    def read_output(self):
        if self.process:
            self.feed(bytes(self.process.readAllStandardOutput()))

    def feed(self, data: bytes, final=False):
        if self.discard_report:
            _, newline, data = data.partition(b"\n")
            self.discard_report = not (newline or final)
            if self.discard_report:
                return
        self.buffer.extend(data)
        lines = self.buffer.split(b"\n")
        self.buffer = lines.pop()
        if not final and len(self.buffer) > 65536 and self.buffer.startswith(locations.PREFIX.encode()):
            # Never forward the tail of a split directory report to the log.
            self.discard_report = True
            self.buffer.clear()
        elif final or len(self.buffer) > 65536:
            lines.append(self.buffer)
            self.buffer = bytearray()
        for raw in lines:
            text = raw.decode("utf-8", errors="replace").strip()
            if text.startswith(locations.PREFIX):
                paths = locations.parse_report(text.removeprefix(locations.PREFIX))
                if self.job == Job.SCAN and not self.stopping and paths is not None:
                    self.directories.emit(paths)
            elif text.startswith(PREFIX):
                if self.job and self.job.live and not self.stopping:
                    progress = Progress.decode(text)
                    if progress:
                        self.progress.emit(progress)
            elif text:
                self.line.emit(text[:2048])

    def stop(self):
        if not self.job or self.stopping:
            return
        self.stopping = True
        if self.job.live or self.job == Job.SCAN:
            self.process.closeWriteChannel()
            self.watchdog.start(1500 if self.job.live else 5000)
        else:
            self.process.kill()

    def force_stop(self):
        if self.stopping and self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            self.line.emit("任务未及时退出，正在结束该任务。")
            self.process.kill()

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.line.emit("错误：无法启动任务，请检查程序文件是否完整。")
            self._exit(1, QProcess.ExitStatus.NormalExit)

    def _exit(self, code, status):
        if not self.process:
            return
        self.watchdog.stop()
        self.read_output()
        self.feed(b"", final=True)
        job, stopped = self.job, self.stopping or code == 130
        if status == QProcess.ExitStatus.CrashExit:
            code = 1
            if job.live and self.binding:
                # A killed interpreter cannot run the player's normal finally block.
                try:
                    helper.WindowsInput(self.binding).release(force=True)
                except (helper.AutoplayError, OSError):
                    self.line.emit("无法确认吹奏键已松开，请检查游戏。")
        self.process.deleteLater()
        self.process = self.job = self.binding = None
        self.stopping = False
        self.finished.emit(job, code, stopped)
