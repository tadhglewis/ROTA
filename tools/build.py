"""Builds the web version into dist/: python3 tools/build.py

It needs only Python. Godot and its web template are downloaded into .engine/ the first time.
On a computer that isn't x86-64 Linux, install Godot 3.6.2 with its export templates and set GODOT to its path.
"""
import hashlib
import io
import os
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

VERSION = "3.6.2"
FROM = f"https://github.com/godotengine/godot/releases/download/{VERSION}-stable/Godot_v{VERSION}-stable_"
EDITOR_SHA256 = "6590e8fe75695dfb1b70b45856116733aa484336b820c75082b7f7c645ca8259"
TEMPLATE_SHA256 = "002c5b09f1d13c06e4e7b9fd33c4532920b549dd03c0538f7b8145b62ef31761"

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / ".engine"
DIST = ROOT / "dist"
OUTSIDE_THE_GAME = {".git", ".engine", ".import", "dist", "tools"}


def checked(data: bytes, sha256: str, name: str) -> bytes:
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SystemExit(f"{name} is not the file it should be")
    return data


class RemoteFile(io.RawIOBase):
    """Reads parts of a file on the web, because we need 5 MB of the 527 MB of templates."""

    def __init__(self, url: str):
        self.at = 0
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD")) as answer:
            self.url, self.size = answer.url, int(answer.headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, offset, whence=0):
        self.at = [0, self.at, self.size][whence] + offset
        return self.at

    def readinto(self, buffer):
        end = min(self.at + len(buffer), self.size)
        if end <= self.at:
            return 0
        request = urllib.request.Request(self.url, headers={"Range": f"bytes={self.at}-{end - 1}"})
        with urllib.request.urlopen(request) as answer:
            if answer.status != 206:
                raise SystemExit("The server sent the whole file instead of a part")
            data = answer.read()
        buffer[:len(data)] = data
        self.at += len(data)
        return len(data)


def godot() -> str:
    if os.environ.get("GODOT"):
        return os.environ["GODOT"]
    editor = ENGINE / f"godot-{VERSION}"
    template = ENGINE / f"data/godot/templates/{VERSION}.stable/webassembly_release.zip"
    if not editor.exists():
        print(f"Downloading Godot {VERSION}", flush=True)
        with urllib.request.urlopen(f"{FROM}linux_headless.64.zip") as answer:
            data = checked(answer.read(), EDITOR_SHA256, "Godot")
        ENGINE.mkdir(exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            editor.write_bytes(archive.read(archive.namelist()[0]))
        editor.chmod(0o755)
    if not template.exists():
        print("Downloading the web template", flush=True)
        with zipfile.ZipFile(io.BufferedReader(RemoteFile(f"{FROM}export_templates.tpz"), 1 << 20)) as archive:
            data = checked(archive.read("templates/webassembly_release.zip"), TEMPLATE_SHA256, "The web template")
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_bytes(data)
    os.environ["XDG_DATA_HOME"] = str(ENGINE / "data")
    return str(editor)


def main():
    engine = godot()
    # Godot rewrites some project files when it opens them, so it gets a copy.
    game = ENGINE / "game"
    shutil.rmtree(game, ignore_errors=True)
    shutil.copytree(ROOT, game, ignore=lambda folder, names: OUTSIDE_THE_GAME & set(names) if Path(folder) == ROOT else set())
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir()
    done = subprocess.run([engine, "--no-window", "--path", str(game), "--export", "HTML5", str(DIST / "index.html")],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    # Godot can fail without saying so in its exit code.
    if done.returncode or "SCRIPT ERROR" in done.stdout or not (DIST / "index.pck").exists() or not (DIST / "index.wasm").exists():
        raise SystemExit(done.stdout[-6000:] + "\nGodot couldn't export the game")
    shutil.copy(ROOT / "LICENSE", DIST / "LICENSE.txt")
    shutil.copy(ROOT / "addons/steam_api/LICENSE", DIST / "LICENSE-godot-steam-api.txt")
    for file in sorted(DIST.iterdir()):
        print(f"{file.stat().st_size:>10} {file.name}")


main()
