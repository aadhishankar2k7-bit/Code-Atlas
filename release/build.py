"""Build local artifacts for the current platform. Never uploads releases."""

import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
NAME = "Code Atlas"
SYSTEM = platform.system()


def run(*args):
    subprocess.run(list(map(str, args)), cwd=ROOT, check=True)


def windows():
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    run(
        compiler,
        "/nologo",
        "/target:winexe",
        "/platform:x64",
        "/win32icon:atlas.ico",
        f"/resource:{DIST / 'Code Atlas.exe'},CodeAtlas",
        f"/out:{DIST / 'Code Atlas Setup.exe'}",
        "/reference:System.Windows.Forms.dll",
        "/reference:System.Drawing.dll",
        "/reference:Microsoft.CSharp.dll",
        ROOT / "release" / "Setup.cs",
    )


def linux():
    machine = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for folder in [
            "DEBIAN",
            "usr/bin",
            "usr/share/applications",
            "usr/share/icons/hicolor/512x512/apps",
        ]:
            (root / folder).mkdir(parents=True, exist_ok=True)
        shutil.copy2(DIST / NAME, root / "usr/bin/code-atlas")
        shutil.copy2(
            ROOT / "docs/icon.png", root / "usr/share/icons/hicolor/512x512/apps/code-atlas.png"
        )
        (root / "DEBIAN/control").write_text(
            f"""Package: code-atlas
Version: 1.1.0
Architecture: {machine}
Maintainer: Code Atlas
Section: devel
Priority: optional
Description: Local interactive source code maps
""",
            encoding="utf8",
        )
        (root / "usr/share/applications/code-atlas.desktop").write_text(
            """[Desktop Entry]
Type=Application
Name=Code Atlas
Exec=/usr/bin/code-atlas
Icon=code-atlas
Categories=Development;
Terminal=false
""",
            encoding="utf8",
        )
        run("dpkg-deb", "--root-owner-group", "--build", root, DIST / f"Code-Atlas-{machine}.deb")


def apple():
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        run("ditto", DIST / "Code Atlas.app", stage / "Code Atlas.app")
        (stage / "Applications").symlink_to("/Applications")
        run(
            "hdiutil",
            "create",
            "-ov",
            "-volname",
            NAME,
            "-srcfolder",
            stage,
            "-format",
            "UDZO",
            DIST / "Code-Atlas.dmg",
        )
        run("hdiutil", "verify", DIST / "Code-Atlas.dmg")


def build():
    DIST.mkdir(exist_ok=True)
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--windowed",
        "--name",
        NAME,
        "--collect-all",
        "tree_sitter_language_pack",
    ]
    if SYSTEM == "Darwin":
        args.extend(
            [
                "--onedir",
                "--icon",
                "release/atlas.icns",
                "--osx-bundle-identifier",
                "local.codeatlas.desktop",
            ]
        )
    else:
        args.append("--onefile")
    if SYSTEM == "Windows":
        args.extend(["--icon", "atlas.ico"])
    for folder in ("web", "example", "poly-example"):
        args.extend(["--add-data", f"{folder}:{folder}"])
    run(*args, "launch.py")
    {"Windows": windows, "Linux": linux, "Darwin": apple}[SYSTEM]()
    run(sys.executable, "release/vsix.py")


if __name__ == "__main__":
    build()
