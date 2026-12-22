"""Export CycloneDX dependency inventories for the unsigned candidate build."""
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "boundary-ml 5/electron-app"
MODULES = ROOT / "guardian-android/app/build/reports/runtime-modules.txt"


def python_inputs():
    for name in ("checks.txt", "windows.txt"):
        for line in (ROOT / "ci" / name).read_text(encoding="utf-8").splitlines():
            if line == "-r checks.txt":
                continue
            match = re.fullmatch(r"([\w.-]+)==(\S+) --hash=sha256:([a-f0-9]{64})", line)
            if not match:
                raise ValueError(f"Unrecognized pin in {name}")
            package, version, digest = match.groups()
            key = re.sub(r"[-_.]+", "-", package.lower())
            yield dict(type="library", name=package, version=version,
                       purl=f"pkg:pypi/{key}@{quote(version, safe='')}",
                       hashes=[{"alg": "SHA-256", "content": digest}])


def guardian_modules(lines):
    for line in lines:
        group, name, version = line.split(":")
        yield dict(type="library", group=group, name=name, version=version,
                   purl=f"pkg:maven/{group}/{name}@{quote(version, safe='')}")


def export(path, components):
    items = list(components)
    if not items or len({item["purl"] for item in items}) != len(items):
        raise ValueError("Missing or duplicate dependency identifiers")
    bom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
           "components": items}
    path.write_text(json.dumps(bom, indent=2) + "\n", encoding="utf-8")


def main():
    output = ROOT / "dist/inventory"
    output.mkdir(parents=True, exist_ok=True)
    export(output / "python.cdx.json", python_inputs())
    export(output / "guardian.cdx.json", guardian_modules(
        MODULES.read_text(encoding="utf-8").splitlines()))
    npm = subprocess.check_output(["npm.cmd", "sbom", "--sbom-format=cyclonedx", "--omit=dev"],
                                  cwd=APP)
    data = json.loads(npm)
    if data["bomFormat"] != "CycloneDX" or not data["components"]:
        raise ValueError("Missing desktop dependencies")
    (output / "desktop.cdx.json").write_bytes(npm)


if __name__ == "__main__":
    main()
