"""从仓库根目录运行 python postcontest/run.py --help。默认不联网。"""

import argparse
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent
sys.path.insert(0, str(HOME / "src"))

from core import DATA, OUT, load, require, write  # noqa: E402
from public_sources import prepare, require_pdfs, verify_inputs  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="赛后核查。默认只复算公开计数")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("verify", help="按逐篇计数复算三次全栏 F1 与模型对照")
    sub.add_parser("test", help="运行离线测试")
    download = sub.add_parser("prepare", help="核验并导入 45 份公开原件")
    choice = download.add_mutually_exclusive_group(required=True)
    choice.add_argument("--download", action="store_true", help="从清单中的巨潮资讯链接下载")
    choice.add_argument("--local", type=Path, help="已有 raw 和 supplement/raw 的数据目录")
    sub.add_parser("blocks", help="原页重放、回读准入与合成对照，需提前准备 PDF")
    for command, sample in (
        ("review", "fulltext-example"),
        ("check", "example"),
        ("notice", "notice-example"),
    ):
        subcmd = sub.add_parser(command, help="核查 JSONL，省略 --input 时使用随附示例")
        subcmd.add_argument("--input", type=Path, default=DATA / (sample + ".jsonl"))
        if command == "review":
            subcmd.add_argument("--model", choices=("ds", "glm", "qwen"), default="qwen")
            subcmd.add_argument("--send", action="store_true", help="发送原文给选定模型并可能产生费用")
    args = parser.parse_args()
    verify_inputs()
    if args.command in {None, "verify"}:
        from verify import verify

        verify()
    elif args.command == "test":
        import unittest

        suite = unittest.defaultTestLoader.discover(str(HOME / "tests"))
        require(suite.countTestCases() > 0, "无测试")
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            raise SystemExit(1)
    elif args.command == "prepare":
        prepare(args.local)
    elif args.command == "review":
        from paper import review_file

        review_file(args.input, args.model, args.send)
    elif args.command == "check":
        from financial import check_file

        print(check_file(args.input))
    elif args.command == "notice":
        from adapters.supplement import build
        from notice_check import check_file

        require_pdfs()
        build()
        print(check_file(args.input))
    elif args.command == "blocks":
        require_pdfs()
        from replay import revisions, scope_checks, trace, text_controls

        actual = dict(
            新公告=revisions(), 数值构造=scope_checks(), 插件回读=trace(), 文本构造=text_controls()
        )
        expected = load(HOME / "snapshot/summary.json")
        # 原 71 条研报声明依赖没有随包分发的全文，不能在此重算。
        expected["数值构造"].pop("原声明对齐")
        write(OUT / "blocks/actual.json", actual)
        for name in expected:
            require(
                actual[name] == expected[name],
                f"{name} 与公开记录不同，请查看 results/blocks/actual.json",
            )
            print(name, actual[name])
        print("模块重放通过")


if __name__ == "__main__":
    main()
