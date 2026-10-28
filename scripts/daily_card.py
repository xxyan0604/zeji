# -*- coding: utf-8 -*-
"""每日择吉小红书卡片生成（命令行）。

把某一天的历法信息与七条择吉规则渲染成 1080×1440 竖版 PNG：
当天宜嫁娶生成「宜嫁娶」卡片，不宜则生成带理由的「不宜嫁娶」卡片。

用法：
    python scripts/daily_card.py                          # 今天 -> output/zeji-YYYYMMDD.png
    python scripts/daily_card.py --date 2026-10-12        # 指定日期
    python scripts/daily_card.py --date 2026-10-12 --out card.png
    python scripts/daily_card.py --date 2026-10-01 --days 31        # 从某天起连续生成
    python scripts/daily_card.py --date 2026-10-01 --days 31 --only-good  # 只出吉日卡

依赖：Pillow（画图）+ 项目内置字体查找（Windows / Linux 均可）。
"""
import argparse
import os
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src import card                      # noqa: E402


def _parse_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise SystemExit(f"日期格式应为 YYYY-MM-DD：{text}")


def main():
    parser = argparse.ArgumentParser(description="生成每日择吉小红书卡片 PNG")
    parser.add_argument("--date", help="起始日期 YYYY-MM-DD，默认今天")
    parser.add_argument("--out", help="输出文件路径（只在单日模式下生效）")
    parser.add_argument("--days", type=int, default=1, help="从起始日期起连续生成的天数")
    parser.add_argument("--only-good", action="store_true",
                        help="只输出宜嫁娶的卡片（不适合的日子跳过）")
    parser.add_argument("--dir", default=os.path.join(ROOT, "output"),
                        help="批量模式的输出目录，默认 output/")
    args = parser.parse_args()

    start = _parse_date(args.date) if args.date else date.today()
    if args.days < 1:
        raise SystemExit("--days 至少为 1")

    made, skipped = [], 0
    for offset in range(args.days):
        day_date = start + timedelta(days=offset)
        info = card.card_info(day_date)
        if args.only_good and info["verdict"] != "good":
            skipped += 1
            continue

        if args.days == 1 and args.out:
            path = card.render_card(day_date, out_path=args.out, info=info)
        else:
            path = card.render_card(day_date, info=info)
        made.append(path)
        verdict = "宜嫁娶" if info["verdict"] == "good" else "不宜嫁娶"
        print(f"{day_date} {info['lunar_text']} {verdict} -> {path}")

    print(f"\n完成：生成 {len(made)} 张"
          + (f"，跳过不宜日 {skipped} 天" if args.only_good else ""))


if __name__ == "__main__":
    main()
