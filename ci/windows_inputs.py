"""Recover only pinned external inputs from the public bootstrap release."""
import argparse
import hashlib
import mmap
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "boundary-ml 5"
APP = PROJECT / "electron-app"
STAGING = APP / "staging"
REPO = "VinayKrishnaCV/CareKoala"
SEED = "971976725a10942f6d5cbb461709e744487244588471883e14a2291e8fca118b"
URL = f"https://github.com/{REPO}/releases/download/v0.4.5/CareKoala-Setup-0.4.5-x64.exe"
BASE = "model/models/base/Llama-3.2-1B-Instruct-Q4_K_M.gguf"
ADAPTER = "model/models/carekoala-lora-v5-protect.gguf"
PINS = {
    BASE: "6f85a640a97cf2bf5b8e764087b1e83da0fdb51d7c9fab7d0fece9385611df83",
    ADAPTER: "e09ccb1af4e458852bc1777ebaa437e00f5af7d82220292de30b7676be038f52",
    "easyocr/model/craft_mlt_25k.pth": "4a5efbfb48b4081100544e75e1e2b57f8de3d84f213004b14b85fd4b3748db17",
    "easyocr/model/english_g2.pth": "e2272681d9d67a04e2dff396b6e95077bc19001f8f6d3593c307b9852e1c29e8",
    "redist/vc_redist.x64.exe": "cc0ff0eb1dc3f5188ae6300faef32bf5beeba4bdd6e8e445a9184072096b713b",
    "licenses/LLAMA-3.2-COMMUNITY-LICENSE.txt": "8cc15535a8a34b41888f644b339a1a9eb428af793a4f5e24df58a3e5b1487d74",
    "licenses/LLAMA-3.2-ACCEPTABLE-USE-POLICY.md": "40e2777d7faa6beaf98400654170f414d8ab29b921b5163ad4ea0a1d39894201",
    "licenses/llama.cpp-LICENSE.txt": "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def verify_inputs(engine):
    for member, expected in PINS.items():
        check(digest(engine / member) == expected, f"Input hash mismatch for {member}")


def extract(installer, folder, members, test=False):
    # NSIS wraps the 7z archive with its own header and trailer.
    archive = folder / "payload.7z"
    with installer.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        start = data.find(bytes.fromhex("377abcaf271c"))
        check(data[:2] == b"MZ" and 0 < start < len(data) - 32, "Missing NSIS payload")
        offset, size = struct.unpack_from("<QQ", data, start + 12)
        end = start + 32 + offset + size
        check(size and end <= len(data), "Truncated NSIS payload")
        with archive.open("xb") as target:
            for pos in range(start, end, 4 << 20):
                target.write(data[pos:min(end, pos + (4 << 20))])
    tool = os.environ.get("CK_7Z", "7z")
    if test:
        subprocess.run([tool, "t", archive, "-bsp0"], check=True)
    subprocess.run([tool, "x", archive, "-o" + str(folder), "-y", *members], check=True)


def prepare(installer):
    check(digest(installer) == SEED, "Bootstrap installer hash mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        extract(installer, folder, ["resources/engine/" + p for p in PINS])
        engine = folder / "resources/engine"
        verify_inputs(engine)
        inputs = STAGING / "inputs"
        destinations = {
            "licenses/LLAMA-3.2-COMMUNITY-LICENSE.txt": "downloads/LICENSE",
            "licenses/LLAMA-3.2-ACCEPTABLE-USE-POLICY.md": "downloads/USE_POLICY.md",
            "redist/vc_redist.x64.exe": "downloads/vc_redist.x64.exe",
            "licenses/llama.cpp-LICENSE.txt": "inputs/model/engine/bin/linux-x64/llama-b11036/LICENSE",
        }
        for name in PINS:
            target = STAGING / destinations[name] if name in destinations else inputs / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                check(digest(target) == PINS[name], f"Refusing to replace {target}")
            else:
                shutil.copyfile(engine / name, target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--installer", type=Path)
    args = parser.parse_args()
    if args.installer:
        prepare(args.installer)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            seed = Path(tmp) / "bootstrap.exe"
            with urllib.request.urlopen(URL, timeout=180) as response, seed.open("xb") as file:
                shutil.copyfileobj(response, file, 1 << 20)
            prepare(seed)
