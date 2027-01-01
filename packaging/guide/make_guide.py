"""Print 使用說明.pdf from the package itself: start it, photograph it, stop it.

    python packaging/guide/make_guide.py <folder that contains "app" and "runtime"> [--out FILE]

Run by packaging/build.py; on its own after a change to the
wording in guide.html (any assembled or unzipped package will do).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from check_package import Package, processes  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("home", type=Path)
    ap.add_argument("--out", type=Path, default=HERE / "使用說明.pdf")
    ap.add_argument("--ports", default="8173,8110,8111")
    ap.add_argument("--keep", type=Path, help="keep the pictures and the page in this folder")
    args = ap.parse_args()
    node = shutil.which("node")
    if not node:
        sys.exit("make_guide: node was not found")
    home = args.home.resolve()
    if processes(home):
        sys.exit("make_guide: this package is already running; stop it first")

    work = args.keep.resolve() if args.keep else Path(tempfile.mkdtemp(prefix="pm-guide-"))
    work.mkdir(parents=True, exist_ok=True)
    with Package(home, tuple(int(p) for p in args.ports.split(","))) as package:
        package.start()
        window = work / "window.txt"
        window.write_text(package.window(), encoding="utf-8")
        done = subprocess.run(
            [node, str(HERE / "guide.mjs"), f"http://127.0.0.1:{package.ports[0]}/", str(home / "範例檔案"), str(window),
             str(work), str(args.out.resolve())],
        )  # fmt: skip
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    return done.returncode


if __name__ == "__main__":
    raise SystemExit(main())
