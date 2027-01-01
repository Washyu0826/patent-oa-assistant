"""The product for one person's Windows computer, as one zip.

Whoever got a notice has no Python and no Docker. They unpack this and double-click
one file: no installation, administrator rights or network. The package carries its
own trimmed Python and the built pages.

    python packaging/build.py <out.zip>

does everything: builds the pages, assembles, starts the result once and walks
through it (check_package.py), takes the screenshots for the guide and prints it
(guide/), then zips. ``--skip-guide`` reuses the last guide.

What goes in is an allow-list, on purpose: "everything git does not ignore" would
also carry unrelated personal documents and pieces of the local audit database.
Anything not named here stays out.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata as metadata
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"
GUIDE = PACKAGING / "guide" / "使用說明.pdf"
TOP = "PatentMind_Windows"  # the one folder inside the zip
PRODUCT = "PatentMind"
START = "啟動 PatentMind.bat"
SAMPLES = "範例檔案"

# Product code and data. Paths as git lists them.
CODE_DIRS = ("backend/", "data/calendars/", "data/tenant_dicts/")
CODE_FILES = ("data/case_registry.json",)
# Letters to try, next to the start file. Made by scripts/generate_oa_pdfs.py from
# synthetic cases; git does not list them.
SAMPLE_LETTERS = {
    "data/oa_samples/pdf/oa_CASE-DEMO-003.pdf": "虛構的通知函A.pdf",
    "data/oa_samples/pdf/oa_CASE-DEMO-009.pdf": "虛構的通知函B.pdf",
    "data/oa_samples/pdf/oa_tw_sample.pdf": "虛構的通知函C.pdf",
}
NEVER = re.compile(
    r"(\.db(-wal|-shm|-journal)?$|^data/(backups|audit_archive|audit_outbox|eval)/|(^|/)\.env($|\.local)|\.log$"
    r"|(^|/)(local|__pycache__|research_notes)/|(^|/)secrets\.json$)"
)

# Third-party modules the backend can import but never does in this package:
# mock or a local Gemma, SQLite, memory cache, Windows' own text recognition.
OPTIONAL = {
    "anthropic": "cloud model",
    "redis": "Redis cache",
    "qdrant_client": "Qdrant vectors",
    "psycopg": "Postgres audit store",
    "boto3": "S3 archive",
    "botocore": "S3 archive",
    "sentry_sdk": "error reporting to a server",
    "torch": "real embeddings",
    "transformers": "real embeddings",
    "sentence_transformers": "real embeddings",
    "ckip_transformers": "optional name masking",
    "paddle": "PaddleOCR",
    "paddleocr": "PaddleOCR",
    "pytesseract": "Tesseract",
}
# Needed at run time but never named in an import statement of ours.
IMPLIED = ("uvicorn", "starlette", "python-multipart", "tzdata")

STDLIB_OUT = {
    "site-packages", "test", "idlelib", "tkinter", "turtledemo", "turtle.py", "ensurepip", "lib2to3",
    "pydoc_data", "venv", "__pycache__",
}  # fmt: skip
DLL_OUT = re.compile(r"^(_test|_ctypes_test|_tkinter|tcl|tk\d)", re.I)
DIST_OUT = re.compile(
    r"((^|/)(tests?|testing|__pycache__|includes|isoschematron)/|\.(pyi|pyx|pxd|pxi|h|lib|pdb|c|cpp)$|^\.\./"
    # Of Pillow only what opens a JPEG or a PNG.
    r"|^PIL/_(avif|webp|imagingtk|imagingcms|imagingft|imagingmath|imagingmorph)\.)"
)
ON_DISK = {"python-docx", "certifi"}  # they open their own data files by path
FRONTEND = ROOT / "frontend"


def fail(message: str) -> None:
    sys.exit(f"\nbuild: {message}")


def step(text: str) -> None:
    print(f"\n== {text}", flush=True)


# --------------------------------------------------------------------------- #
# The pages
# --------------------------------------------------------------------------- #


def identity_headers() -> list[str]:
    """The list the dev proxy strips; one source for both."""
    m = re.search(r"IDENTITY_HEADERS\s*=\s*(\[[^\]]+\])", (FRONTEND / "vite.config.js").read_text(encoding="utf-8"))
    names = ast.literal_eval(m.group(1)) if m else []
    if len(names) < 4 or not all(isinstance(n, str) and n.startswith("x-") for n in names):
        fail("could not read IDENTITY_HEADERS from frontend/vite.config.js")
    return names


def security_headers(node: str, index: Path) -> dict[str, str]:
    """What nginx sends with the pages in the container, for these pages."""
    written = subprocess.run(
        [node, str(FRONTEND / "docker" / "gen-csp.mjs"), str(index)], capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout
    found = dict(re.findall(r'^add_header (\S+) "([^"]+)" always;$', written, re.M))
    return found if "Content-Security-Policy" in found else fail("gen-csp.mjs wrote no content policy")


def build_pages(web: Path) -> None:
    # Vite writes VITE_* values into the pages for everybody to read. A value in the
    # environment wins over frontend/.env.local, where this computer keeps its own.
    env = {k: v for k, v in os.environ.items() if not k.startswith("VITE_")}
    env |= {"VITE_DEMO_LOGIN_SECRET": "", "VITE_ACCOUNTS": "none", "NODE_OPTIONS": "--max-old-space-size=1024"}
    node = shutil.which("node") or fail("node was not found; it is needed to build the pages")
    done = subprocess.run(
        [node, "node_modules/vite/bin/vite.js", "build", "--outDir", str(web / "dist"), "--emptyOutDir"],
        cwd=FRONTEND, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )  # fmt: skip
    if done.returncode:
        fail(f"the pages did not build:\n{(done.stdout + done.stderr)[-3000:]}")
    notes = {"identity_headers": identity_headers(), "headers": security_headers(node, web / "dist" / "index.html")}
    (web / "build.json").write_text(json.dumps(notes, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- #
# The private Python
# --------------------------------------------------------------------------- #


def backend_modules() -> set[str]:
    """Top-level names every backend file imports, lazily or not."""
    names: set[str] = set()
    for path in (ROOT / "backend").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.add(node.module.split(".")[0])
    return names - set(sys.stdlib_module_names) - {"backend", "data"} - set(OPTIONAL)


def needed_distributions() -> list[str]:
    from packaging.requirements import Requirement

    owners = metadata.packages_distributions()
    todo = list(IMPLIED)
    for module in sorted(backend_modules()):
        if module not in owners:
            fail(f"the backend imports {module!r}, which is not installed here: install it or list it in OPTIONAL")
        todo.append(owners[module][0])
    seen: dict[str, str] = {}
    while todo:
        dist = metadata.distribution(todo.pop())
        key = re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower()
        if key in seen:
            continue
        seen[key] = dist.metadata["Name"]
        for line in dist.requires or []:
            req = Requirement(line)
            if req.marker is None or req.marker.evaluate({"extra": ""}):
                todo.append(req.name)
    return sorted(seen.values(), key=str.lower)


def copy_runtime(runtime: Path) -> dict[str, list[str]]:
    """The interpreter, its library and the packages: name -> files in site-packages."""
    base = Path(sys.base_prefix)
    if not (base / "BUILD").is_file() or sys.version_info[:2] != (3, 13):
        fail(f"needs the relocatable CPython 3.13 that uv installs; this one is {base}")
    runtime.mkdir(parents=True)
    for name in ("python.exe", "python3.dll", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(base / name, runtime / name)
    shutil.copytree(
        base / "Lib", runtime / "Lib",
        ignore=lambda d, names: STDLIB_OUT.intersection(names) if Path(d) == base / "Lib" else {"__pycache__"} & set(names),
    )  # fmt: skip
    shutil.copytree(base / "DLLs", runtime / "DLLs", ignore=lambda _d, names: [n for n in names if DLL_OUT.match(n)])

    site = runtime / "Lib" / "site-packages"
    packages: dict[str, list[str]] = {}
    for name in needed_distributions():
        packages[name] = []
        dist = metadata.distribution(name)
        for f in dist.files or fail(f"{name} has no file list"):
            rel = str(f).replace("\\", "/")
            src = Path(dist.locate_file(f))
            if DIST_OUT.search(rel) or not src.is_file():
                continue
            dst = site / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            packages[name].append(rel)
    return packages


def compile_with(runtime: Path, *what: Path, beside: bool = False) -> None:
    """Compiled once here instead of on the first start. Unchecked: unzipping
    changes the file times that a normal .pyc is compared with. ``-s``: compiled
    files name their source, and that must not be a folder of this computer."""
    done = subprocess.run(
        [str(runtime / "python.exe"), "-I", "-B", "-m", "compileall", "-q", *(["-b"] if beside else []),
         "-s", str(runtime.parent), "--invalidation-mode", "unchecked-hash", *map(str, what)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )  # fmt: skip
    if done.returncode:
        fail(f"the packaged Python could not compile {what[0].name}:\n{done.stdout[-2000:]}{done.stderr[-2000:]}")


def pack_library(runtime: Path, packages: dict[str, list[str]]) -> None:
    """Move whatever can be read from an archive into one file.

    Explorer takes almost two minutes to unpack four thousand small files. Python
    looks for ``python313.zip`` next to its program first, so the standard library
    and the pure-Python packages go there. Left on disk: packages with binary
    parts, which Windows can only load from a file, and ON_DISK."""
    lib = runtime / "Lib"
    site = lib / "site-packages"
    compile_with(runtime, lib, beside=True)
    moved = [(p, p.relative_to(lib).as_posix()) for p in lib.rglob("*.pyc") if site not in p.parents]
    for name, files in packages.items():
        if name.lower() in ON_DISK or any(f.endswith((".pyd", ".dll")) for f in files):
            continue
        moved += [(site / f, f) for f in (x + "c" if x.endswith(".py") else x for x in files)]
    # Stored, not compressed: read at every start, and the outer zip compresses it.
    with zipfile.ZipFile(runtime / "python313.zip", "w", zipfile.ZIP_STORED) as z:
        for path, name in sorted(moved, key=lambda m: m[1]):
            z.write(path, name)
    for child in lib.iterdir():
        if child != site:
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    for path, _name in moved:
        if site in path.parents:
            path.unlink()
            path.with_suffix(".py").unlink(missing_ok=True)
    for source in list(site.rglob("*.py")):  # the compiled one is beside it
        if source.with_suffix(".pyc").is_file():
            source.unlink()
    for folder in sorted((d for d in site.rglob("*") if d.is_dir()), key=lambda d: -len(d.parts)):
        if not any(folder.iterdir()):
            folder.rmdir()


# --------------------------------------------------------------------------- #
# What we owe to others
# --------------------------------------------------------------------------- #

LICENCE_FILE = re.compile(r"(^|/)(licen[cs]es?|copying|notice|authors)([-._][^/]*)?$|\.dist-info/licenses/.+[^/]$", re.I)
# Development dependencies that leave a few lines of their own in the built pages.
IN_THE_PAGES = {"tailwindcss", "tw-animate-css", "vite", "rolldown"}
RULE = "\n" + "=" * 78 + "\n"


def python_notices(names: list[str]) -> str:
    out = []
    for name in names:
        dist = metadata.distribution(name)
        said = dist.metadata.get("License-Expression") or (dist.metadata.get("License") or "").strip().split("\n")[0][:80]
        if not said or said.startswith("Copyright"):  # some put the whole text there
            said = "; ".join(c.split("::")[-1].strip() for c in dist.metadata.get_all("Classifier") or [] if c.startswith("License"))
        files = [Path(dist.locate_file(f)) for f in dist.files or [] if LICENCE_FILE.search(str(f).replace("\\", "/"))]
        texts = [p.read_text(encoding="utf-8", errors="replace").strip() for p in files if p.is_file() and p.suffix not in (".py", ".pyc")]
        if not texts:
            fail(f"no licence text for the Python package {name}")
        out.append(f"{name} {dist.version}\n授權：{said}\n\n" + "\n\n".join(texts))
    return RULE.join(out)


def page_notices() -> str:
    """Every package the pages can contain: what the lock file installs outside development."""
    lock = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    out = []
    for path, meta in sorted(lock.items()):
        name = path.rpartition("node_modules/")[2]
        folder = FRONTEND / path
        if not name or (meta.get("dev") and name not in IN_THE_PAGES) or not folder.is_dir():
            continue
        texts = [p.read_text(encoding="utf-8", errors="replace").strip() for p in sorted(folder.iterdir()) if p.is_file() and LICENCE_FILE.search(p.name)]
        said = meta.get("license") or json.loads((folder / "package.json").read_text(encoding="utf-8")).get("license") or "?"
        out.append(f"{name} {meta.get('version')}\n授權：{said}\n\n" + ("\n\n".join(texts) or "（套件本身沒有附授權檔）"))
    shadcn = (PACKAGING / "licences" / "shadcn-ui.txt").read_text(encoding="utf-8").strip()
    out.append("shadcn/ui（按鈕、卡片等元件由它改來）\n授權：MIT\n\n" + shadcn)
    if len(out) < 40:
        fail(f"only {len(out)} packages found for the pages' notices; run npm install in frontend/")
    return RULE.join(out)


def write_notices(home: Path, packages: list[str]) -> None:
    folder = home / "授權聲明"
    folder.mkdir()
    texts = PACKAGING / "licences"
    version = ".".join(map(str, sys.version_info[:3]))

    def put(name: str, text: str) -> None:
        # Notepad on an older Windows shows bare line feeds as one long line.
        (folder / name).write_text(text.replace("\r\n", "\n").rstrip() + "\n", encoding="utf-8-sig", newline="\r\n")

    put(
        "0_先看這裡.txt",
        """這個資料夾寫的是 PatentMind 用了哪些別人的程式，以及它們的授權條件。

1_PatentMind.txt　　　我們自己的授權（Apache License 2.0）和聲明
2_Python執行環境.txt　隨附的 Python 和裡面的程式庫、微軟的執行檔
3_Python套件.txt　　　後端用的套件，一個一個附授權全文
4_網頁套件.txt　　　　網頁用的套件，一個一個附授權全文
5_LGPL-2.1.txt　　　　lxml 裡的 iconv 適用的授權全文
6_假日表來源.txt　　　算期限用的假日資料從哪裡來

模型不在這個安裝包裡。要用真的模型，請自己透過 Ollama 下載：
Google 的 Gemma 4（gemma4:12b-it-qat，約 7.2 GB；沒有顯示卡用 gemma4:e2b-it-qat，約 4.3 GB），
授權為 Apache License 2.0。Ollama 是另一家公司的軟體，下載前請閱讀它的服務條款（須年滿 18 歲）。
PatentMind 與 Google、Ollama 沒有合作或背書關係。

字型沒有放進來，網頁用的是你電腦上原本就有的字型。
""",
    )
    put("1_PatentMind.txt", (ROOT / "LICENSE").read_text(encoding="utf-8") + RULE + (ROOT / "NOTICE").read_text(encoding="utf-8"))
    part = {p.stem: p.read_text(encoding="utf-8").strip() for p in texts.glob("*.txt")}
    put(
        "2_Python執行環境.txt",
        RULE.join(
            [
                f"Python {version}（python-build-standalone 的 Windows 版）\n\n"
                "我們改了什麼：拿掉 test、tkinter、idlelib、turtledemo、ensurepip、lib2to3、pydoc_data、venv，"
                "其餘標準函式庫編譯後放進 python313.zip。程式本身沒有修改。\n\n"
                + (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8", errors="replace").strip(),
                "OpenSSL（libcrypto-3-x64.dll、libssl-3-x64.dll）\n授權：Apache License 2.0，全文見 1_PatentMind.txt\n來源：https://www.openssl.org/",
                "SQLite（sqlite3.dll）　公眾領域\nXZ Utils 的 liblzma（_lzma.pyd）　0BSD",
                "expat（pyexpat.pyd）\n\n" + part["expat"],
                "libffi（libffi-8.dll）\n\n" + part["libffi"],
                "libmpdec（_decimal.pyd）\n\n" + part["libmpdec"],
                "zlib（zlib1.dll）\n\n" + part["zlib"],
                "Microsoft Visual C++ 執行檔（vcruntime140.dll、vcruntime140_1.dll、msvcp140 開頭的檔案）\n\n"
                "Microsoft 可散布程式碼。只能隨這個程式在 Windows 上使用；不得修改、不得移除著作權標示、"
                "不得用在其他平台，也不得還原工程，法律允許的除外。微軟沒有為這個程式背書。",
            ]
        ),
    )
    put("3_Python套件.txt", python_notices(packages))
    put("4_網頁套件.txt", page_notices())
    put(
        "5_LGPL-2.1.txt",
        f"lxml {metadata.version('lxml')} 的執行檔裡編入了 GNU libiconv，它適用下面的 GNU LGPL 2.1。\n"
        f"我們沒有修改它。原始碼：lxml 在 https://pypi.org/project/lxml/{metadata.version('lxml')}/#files，"
        "libiconv 在 https://www.gnu.org/software/libiconv/。\n"
        "想換成自己編譯的版本，把 runtime\\Lib\\site-packages\\lxml 換掉就可以。\n" + RULE + part["LGPL-2.1"],
    )
    put("6_假日表來源.txt", (ROOT / "data" / "calendars" / "README.md").read_text(encoding="utf-8"))
    print(f"   notices: {len(packages)} Python packages, {(folder / '4_網頁套件.txt').read_text(encoding='utf-8-sig').count('授權：')} for the pages")


# --------------------------------------------------------------------------- #
# The product folder
# --------------------------------------------------------------------------- #


def product_files() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode("utf-8").split("\0")
    return [
        f
        for f in listed
        if f and (f.startswith(CODE_DIRS) or f in CODE_FILES) and not NEVER.search(f) and (ROOT / f).is_file()
    ]


def assemble(stage: Path) -> Path:
    home = stage / TOP / PRODUCT
    app = home / "app"
    step("building the pages")
    build_pages(app / "web")
    step("copying the private Python")
    packages = copy_runtime(home / "runtime")
    pack_library(home / "runtime", packages)
    print(f"   {len(packages)} packages: {', '.join(packages)}")
    write_notices(home, list(packages))
    step("copying the product")
    files = product_files()
    for f in files:
        (app / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, app / f)
    print(f"   {len(files)} files")
    shutil.copy2(PACKAGING / "launcher.py", app / "launcher.py")
    # cmd misreads a UTF-8 batch file with bare line feeds.
    bat = (PACKAGING / "start.bat").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    (home / START).write_bytes(bat)
    (home / SAMPLES).mkdir()
    for src, name in SAMPLE_LETTERS.items():
        if (ROOT / src).is_file():
            shutil.copy2(ROOT / src, home / SAMPLES / name)
        else:
            print(f"   WARNING: no {src} (run scripts/generate_oa_pdfs.py)")
    subprocess.run(
        [sys.executable, "-X", "utf8", str(PACKAGING / "sample_photo.py"), str(home / SAMPLES / "翻拍的通知函.jpg")],
        check=True,
    )
    compile_with(home / "runtime", app / "backend", app / "launcher.py")
    return home


def check_nothing_private(home: Path) -> None:
    """No value from this computer's own settings, and none of its folders, may be in the package."""
    found: set[str] = set()
    values: dict[str, bytes] = {}
    for env_file in (ROOT / ".env", FRONTEND / ".env.local"):
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                key, _, value = line.partition("=")
                value = value.strip().strip("\"'")
                if re.search(r"SECRET|TOKEN|KEY|PASSWORD", key) and len(value) >= 12:
                    values[key.strip()] = value.encode()
    user = Path.home().name
    here = [form.encode() for form in (str(ROOT), str(ROOT).replace("\\", "\\\\"), ROOT.as_posix())]
    for path in home.rglob("*"):
        if not path.is_file():
            continue
        if NEVER.search(path.relative_to(home).as_posix().replace("__pycache__/", "")):
            found.add(f"forbidden file {path.name}")
        data = path.read_bytes()
        found |= {f"the value of {k} in {path.name}" for k, v in values.items() if v in data}
        text = path.suffix in (".py", ".js", ".json", ".html", ".bat")
        if any(h in data for h in here) or (text and f"Users\\{user}\\".encode() in data):
            found.add(f"a path of this computer in {path.name}")
    if found:
        fail("stopped, the package would carry: " + "; ".join(sorted(found)))


def run_checked(what: str, command: list[str]) -> None:
    if subprocess.run(command).returncode:
        fail(f"{what} failed (see above)")


def write_zip(out: Path, stage: Path, product: list[Path]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(GUIDE, f"{TOP}/先看這裡_{GUIDE.name}")
        for path in product:
            z.write(path, path.relative_to(stage).as_posix())
    longest = max(len(p.relative_to(stage).as_posix()) for p in product)
    # Whoever downloads it can compare this with the number on the page it came from.
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(
        f"   the guide + {len(product)} files -> {out} "
        f"({out.stat().st_size / 1e6:.1f} MB; longest path inside {longest} characters)\n   SHA-256 {digest}"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--stage", type=Path, default=ROOT / "tmp" / "windows_package", help="where to assemble")
    ap.add_argument("--skip-guide", action="store_true", help="put in the guide that is already there")
    ap.add_argument("--skip-check", action="store_true", help="do not start the result (not for the final build)")
    args = ap.parse_args()
    if sys.platform != "win32":
        fail("the package is for Windows and is built on Windows")

    began = time.monotonic()
    stage = args.stage.resolve()
    if stage.exists():
        if not (stage / ".package-stage").is_file() and any(stage.iterdir()):
            fail(f"{stage} exists and was not made by this script")
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    (stage / ".package-stage").write_text("safe to delete\n", encoding="ascii")

    home = assemble(stage)
    check_nothing_private(home)
    product = sorted(p for p in home.rglob("*") if p.is_file())  # before a run adds its own files

    if not args.skip_check:
        step("starting it once and walking through it")
        run_checked("the walk-through", [sys.executable, "-X", "utf8", str(PACKAGING / "check_package.py"), str(home)])
    if not args.skip_guide:
        step("taking the screenshots and printing the guide")
        run_checked("the guide", [sys.executable, "-X", "utf8", str(PACKAGING / "guide" / "make_guide.py"), str(home)])
    step("zipping")
    write_zip(args.out.resolve(), stage, product)
    print(f"   done in {time.monotonic() - began:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
