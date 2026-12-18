"""Build the Windows x64 desktop app from local Electron, GSAP and Anaconda."""
import argparse
import hashlib
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = ROOT / ".build"
PYTHON = Path(sys.base_prefix)
CSC = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"


def make_icon(dest):
    icon = Image.new("RGBA", (512, 512))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((10, 10, 502, 502), radius=108, fill="#101924")
    for n in (192, 256, 320):
        for a, b in [(68, 129), (383, 444)]:
            draw.line((a, n, b, n), "#ff624c", 24)
            draw.line((n, a, n, b), "#ff624c", 24)
    draw.rounded_rectangle((118, 118, 394, 394), 46, outline="#ff624c", width=29)
    draw.rounded_rectangle((194, 194, 318, 318), 20, fill="#45d29b")
    icon.save(dest, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])


def copy_python(dest):
    dest.mkdir(parents=True, exist_ok=True)
    version = "python%d%d" % sys.version_info[:2]
    for name in ("python.exe", version + ".dll", "python3.dll", "LICENSE_PYTHON.txt",
                 "vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
        shutil.copy2(PYTHON / name, dest)
    for name in ("_socket", "select", "_hashlib", "_ssl", "_bz2", "_lzma", "unicodedata",
                 "_decimal", "_queue", "pyexpat", "_uuid", "_wmi"):
        shutil.copy2(PYTHON / "DLLs" / (name + ".pyd"), dest)
    for name in ("libcrypto-3-x64", "libssl-3-x64", "zlib", "libbz2", "liblzma",
                 "libmpdec-4", "expat", "libexpat"):
        shutil.copy2(PYTHON / "Library/bin" / (name + ".dll"), dest)
    for license_file in (PYTHON / "pkgs").glob("openssl-*/info/licenses/LICENSE.txt"):
        shutil.copy2(license_file, dest / "LICENSE_OPENSSL.txt")
    lib = PYTHON / "Lib"
    with ZipFile(dest / (version + ".zip"), "w", ZIP_DEFLATED) as archive:
        for folder in [lib, *[p for p in lib.iterdir() if p.is_dir() and p.name not in {
                "site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip"}]]:
            files = folder.glob("*.py") if folder == lib else folder.rglob("*.py")
            for f in files:
                archive.write(f, f.relative_to(lib))
    (dest / (version + "._pth")).write_text(version + ".zip\n.\n", encoding="ascii")
    shutil.copy2(HERE / "backend.py", dest)
    (dest / "tlsim").mkdir(exist_ok=True)
    for f in (ROOT / "tlsim").glob("*.py"):
        shutil.copy2(f, dest / "tlsim")


def stage(electron, gsap, stage_dir, test=False):
    resources = stage_dir / "resources"
    app = resources / "app"
    backend = resources / "backend"
    app.mkdir(parents=True, exist_ok=True)
    for f in electron.iterdir():
        if f.is_file():
            shutil.copy2(f, stage_dir / ("TLSim.exe" if f.name == "electron.exe" else f.name))
    locales = stage_dir / "locales"
    locales.mkdir(exist_ok=True)
    for locale in ("en-US.pak", "zh-CN.pak", "zh-TW.pak"):
        shutil.copy2(electron / "locales" / locale, locales)
    for name in ("main.js", "preload.js", "package.json"):
        shutil.copy2(HERE / name, app)
    make_icon(app / "workbench.ico")
    if test:
        shutil.copy2(HERE / "smoke.js", app)
        main = app / "main.js"
        main.write_text(main.read_text(encoding="utf-8").replace(
            "webPreferences: {", "webPreferences: { offscreen: true,"), encoding="utf-8")
        pkg = app / "package.json"
        pkg.write_text(pkg.read_text().replace("main.js", "smoke.js"))
    copy_python(backend)
    frontend = backend / "frontend"
    shutil.copytree(ROOT / "frontend", frontend, dirs_exist_ok=True)
    index = frontend / "index.html"
    html = index.read_text(encoding="utf-8")
    for name in ("gsap.min.js", "ScrollTrigger.min.js", "Flip.min.js"):
        shutil.copy2(gsap / name, frontend / "js")
    html = html.replace("https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/", "js/")
    if "https://" in html:
        raise ValueError("Unexpected external dependency")
    index.write_text(html, encoding="utf-8")
    print(stage_dir)


def package(stage_dir):
    payload = BUILD / "bundle.zip"
    with ZipFile(payload, "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for f in stage_dir.rglob("*"):
            if f.is_file():
                archive.write(f, f.relative_to(stage_dir))
    with payload.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()[:20]
    source = BUILD / "Build.cs"
    source.write_text('static class Build { public const string Id = "' + digest + '"; }')
    dest = ROOT / "dist/TL仿真工坊.exe"
    dest.parent.mkdir(exist_ok=True)
    subprocess.run([CSC, "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
                    "/codepage:65001", "/reference:System.IO.Compression.dll",
                    "/reference:System.IO.Compression.FileSystem.dll",
                    "/reference:System.Windows.Forms.dll",
                    "/win32icon:" + str(stage_dir / "resources/app/workbench.ico"),
                    "/resource:" + str(payload) + ",bundle.zip", "/out:" + str(dest),
                    HERE / "Launcher.cs", source], check=True)
    print(dest, digest, dest.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--electron", type=Path, default=Path(
        r"L:\LLITECOL\CSdiy\Programing\MyDeno\demo\electron\node_modules\electron\dist"))
    parser.add_argument("--gsap", type=Path, default=Path(
        r"L:\LLITECOL\CSdiy\PersonalWebsite\code\node_modules\gsap\dist"))
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    if args.test:
        stage(args.electron, args.gsap, BUILD / "test-win-x64", test=True)
    else:
        with tempfile.TemporaryDirectory(prefix="package-", dir=BUILD) as temp:
            stage(args.electron, args.gsap, Path(temp))
            package(Path(temp))
