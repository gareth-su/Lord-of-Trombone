"""Keyboard-only entry point using the same player and checks as the panel."""

from __future__ import annotations

import os
from pathlib import Path

import trombone_autoplay as cli

CHOICES = {
    "1": ("自动演奏 · 请先在游戏中选好自定义曲", ("follow",)),
    "2": ("等待下一局 · 请在游戏中点重试", ("follow", "--wait-for-game", "--timeout", "120")),
    "3": ("启动游戏", ("launch",)),
    "4": ("检查游戏版本和读取权限", ("doctor",)),
    "5": ("扫描曲库", ("list", "--summary-only")),
    "6": ("搜索曲库", ("search",)),
    "7": ("预览谱面", ("preview",)),
}


def main() -> int:
    os.chdir(Path(__file__).resolve().parent)
    cli.configure_stdio()
    while True:
        print(f"\n{cli.APP_NAME} {cli.APP_VERSION}    演奏时按 Esc 停止\n")
        for digit, (title, _) in CHOICES.items():
            print(f"   {digit}   {title}")
        print("   0   退出\n")
        try:
            choice = input("请选择 > ").strip()
            if choice in {"0", "q", "Q"}:
                return 0
            if choice not in CHOICES:
                continue
            args = list(CHOICES[choice][1])
            if choice in {"6", "7"}:
                value = input("曲名或作者 > " if choice == "6" else "编号、曲名或文件路径 > ").strip().strip('"')
                if not value:
                    continue
                args.extend(["--", value])
            cli.main(args)
        except (EOFError, KeyboardInterrupt):
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
