"""供 cron / 任务计划程序调用的单次入口。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hotradar.cli import main

raise SystemExit(main(["run", *sys.argv[1:]]))
