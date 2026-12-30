"""Presentation-only recovery suggestions for known player messages."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Remedy:
    title: str
    hint: str
    button: str
    icon: str
    action: str


def diagnose(reason: str, available: bool) -> Remedy:
    """Only choose a visible suggestion. Unrecognized failures never trigger game input."""
    if not available:
        return Remedy("未检测到游戏", "请确认 Steam 已启动，再打开游戏。", "启动游戏", "launch", "launch")
    if "禁用鼠标吹奏" in reason or "没有可用的吹奏键" in reason:
        return Remedy("请更换吹奏键", "仅本次运行生效，不会自动开局。", "本次改用空格", "check", "space")
    if "游戏版本与已验证" in reason or "版本不匹配" in reason:
        return Remedy("版本不兼容", "查看是否已有适配当前游戏的工具版本。", "查看版本更新", "download", "updates")
    if any(s in reason for s in ("鼠标控制音高", "绝对位置", "自动吹奏", "游戏鼠标设置")):
        return Remedy("请调整游戏设置", "在游戏中修改设置后，重新选择曲目。", "查看设置说明", "book", "setup")
    if "所选谱面与本局不一致" in reason:
        return Remedy("谱面不匹配", "本次核对已结束。可重新选谱或直接返回。", "重新选谱", "library", "library")
    if "仅支持本地自定义曲" in reason or "没有可演奏的音符" in reason:
        return Remedy("请更换曲目", "请在游戏里选择自定义曲或工坊曲。", "查看选曲说明", "book", "setup")
    for mark, title in (
        ("游戏已暂停", "游戏已暂停"), ("不在前台", "游戏失去焦点"), ("尺寸或位置", "游戏窗口已变化"),
        ("本局已重置", "本局已重置"), ("首音已经过去", "已错过首音"), ("未能赶上首音", "已错过首音"),
        ("游戏时钟未推进", "游戏时钟停滞"), ("没有找到新开局", "等待开局超时"),
    ):
        if mark in reason:
            return Remedy(title, "点击下方按钮，再到游戏中点「重试」。", "等待下一局", "clock", "wait")
    if any(s in reason for s in ("权限", "安装目录", "游戏进程", "无法核对游戏版本", "只读连接")):
        return Remedy("无法连接游戏", "确认权限与安装位置，再做只读检查。", "检查游戏", "shield", "check")
    return Remedy("演奏未完成", "请查看本次日志，确认原因后再开局。", "排查指南", "book", "help")
