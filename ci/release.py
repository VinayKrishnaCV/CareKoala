"""Verify CI candidates and signed Guardian releases without publishing them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

from windows_inputs import APP, ROOT, PROJECT, REPO, BASE, ADAPTER, PINS, check, digest, extract, verify_inputs

SIGNER = "77a4153a1d15f89ccf5aac51df6e7a9657002344a655fe05a40fce87f2040730"
PACKAGE = "org.carekoala.guardian"
ANDROID = ROOT / "guardian-android/app"
API = f"https://api.github.com/repos/{REPO}"
SOURCE = f"https://github.com/{REPO}"
LEGACY = "8237b7be259bcb1eac76cae036c0dbb87dc47115"
LEGACY_MANIFEST = "a7b1c5b4249243d68eefd0d61d010fb78a77b57d23cb7ca6b9ca365afb1a58e4"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def versions(tag=None):
    version = read(APP / "package.json")["version"]
    lock = read(APP / "package-lock.json")
    gradle = (ANDROID / "build.gradle").read_text(encoding="utf-8")
    check(re.fullmatch(r"\d+\.\d+\.\d+", version), "Expected a numeric release version")
    check(lock["version"] == lock["packages"][""]["version"] == version, "Stale npm lock")
    check(re.findall(r"versionName '([^']+)'", gradle) == [version], "Android version mismatch")
    code, = re.findall(r"versionCode (\d+)", gradle)
    check(tag is None or tag == "v" + version, "Tag does not match source versions")
    return version, int(code)


def names(version):
    return f"CareKoala-Setup-{version}-x64.exe", f"CareKoala-Guardian-{version}.apk"


def identity(commit, tag):
    check(re.fullmatch("[0-9a-f]{40}", commit), "Invalid commit")
    version, code = versions(tag)
    return dict(version=version, source_repository=SOURCE, source_commit=commit,
                source_tag="v" + version, version_code=code)


def windows(path, version, inspect=True):
    cmd = (
        "$ErrorActionPreference='Stop'; $f=Get-Item -LiteralPath $env:CK_INSTALLER; "
        "@($f.VersionInfo.ProductName, $f.VersionInfo.ProductVersion, "
        "(Get-AuthenticodeSignature -LiteralPath $f.FullName).Status.ToString()) | ConvertTo-Json"
    )
    result = subprocess.check_output(["pwsh.exe", "-NoProfile", "-Command", cmd],
                                     env=dict(os.environ, CK_INSTALLER=str(path.resolve())))
    check(json.loads(result) == ["CareKoala", version, "NotSigned"],
          "Unexpected installer product, version or signature status")
    if not inspect:
        return
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        extract(path, folder, ["resources/app", "resources/engine", "CareKoala.exe"], test=True)
        resources = folder / "resources"
        engine = resources / "engine"
        verify_inputs(engine)
        for path in folder.rglob("*"):
            check(path.name.lower() not in {"carekoala-settings.json", "keystore.properties",
                  ".env", "agents.md", "project_context.md", "handoff.md", "claude.md"}
                  and path.suffix.lower() not in {".pfx", ".jks", ".key", ".keystore"},
                  f"Private file in bundle: {path.name}")
        for required in ("python/python.exe", "llama/llama-server.exe", "licenses/THIRD-PARTY-NOTICES.txt"):
            check((engine / required).is_file(), f"Missing runtime file {required}")
        check((folder / "CareKoala.exe").is_file(), "Missing desktop app")
        app = resources / "app"
        check(read(app / "package.json")["version"] == version, "Wrong packaged app version")
        for src in [*APP.glob("*.js"), *APP.glob("renderer/*"), *APP.glob("python/*.py"),
                    *APP.glob("windows/*.ps1")]:
            if src.is_file():
                check(digest(src) == digest(app / src.relative_to(APP)), f"Source mismatch: {src.name}")
        modules = engine / "backend/boundary_ml"
        for name in ("api", "trained_model", "inference_worker", "trained_prompt", "guardian_worker"):
            check((modules / (name + ".py")).is_file(), f"Missing backend module {name}")
        for module in modules.glob("*.py"):
            check(digest(module) == digest(PROJECT / "boundary_ml" / module.name),
                  f"Backend mismatch: {module.name}")


def apk_payload(path):
    # APK v2/v3 signatures live outside ZIP entries. V1 adds JAR signature files.
    entries = {}
    with zipfile.ZipFile(path) as apk:
        check(len(set(apk.namelist())) == len(apk.namelist()), "Duplicate APK entry")
        for name in sorted(apk.namelist()):
            if re.fullmatch(r"META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))", name, re.I):
                continue
            check(not name.lower().endswith((".keystore", ".jks", ".key", ".pfx", ".pem")),
                  "Unexpected key in APK")
            with apk.open(name) as entry:
                entries[name] = hashlib.file_digest(entry, "sha256").hexdigest()
    check({"AndroidManifest.xml", "classes.dex"} <= entries.keys(), "APK missing app files")
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def android(path, version, code, signed):
    tools = Path(os.environ["ANDROID_HOME"]) / "build-tools/35.0.0"
    info = subprocess.check_output([tools / "aapt.exe", "dump", "badging", path], encoding="utf-8")
    check(info.startswith(f"package: name='{PACKAGE}' versionCode='{code}' versionName='{version}' ")
          and "sdkVersion:'26'" in info and "targetSdkVersion:'35'" in info
          and "application-debuggable" not in info, "Unexpected APK identity or build variant")
    java = Path(os.environ["JAVA_HOME"]) / "bin/java.exe"
    result = subprocess.run([java, "-jar", tools / "lib/apksigner.jar", "verify", "--verbose",
                             "--print-certs", path], capture_output=True, text=True)
    if signed:
        fingerprints = re.findall(r"Signer #\d+ certificate SHA-256 digest: (\w+)", result.stdout)
        check(result.returncode == 0 and fingerprints == [SIGNER], "Invalid Guardian signature")
    else:
        check(result.returncode != 0 and "DOES NOT VERIFY" in result.stderr + result.stdout,
              "CI requires an unsigned release APK")
    return apk_payload(path)


def build(folder, meta, run):
    check(run.isdigit(), "Expected workflow run ID")
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    check(attempt.isdigit(), "Expected workflow run attempt")
    version = meta["version"]
    exe, apk = names(version)
    installer = APP / "dist" / exe
    unsigned = ANDROID / "build/outputs/apk/release/app-release-unsigned.apk"
    windows(installer, version)
    payload = android(unsigned, version, meta["version_code"], False)
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(installer, folder / exe)
    unsigned_name = apk.replace(".apk", "-unsigned.apk")
    shutil.copyfile(unsigned, folder / unsigned_name)
    write(folder / "build.json", dict(meta, run_id=run, run_attempt=attempt, windows_sha256=digest(installer),
          unsigned_apk_sha256=digest(unsigned), apk_payload_sha256=payload,
          model_inputs=PINS, windows_signed=False))


def artifact(path, platform):
    return dict(name=path.name, platform=platform, bytes=path.stat().st_size, sha256=digest(path))


def metadata(folder, meta, record):
    version = meta["version"]
    exe, apk = names(version)
    win = artifact(folder / exe, "windows")
    phone = artifact(folder / apk, "android")
    win.update(architecture="x64", authenticode_signed=False)
    phone.update(package=PACKAGE, version_code=meta["version_code"], minimum_sdk=26,
                 target_sdk=35, signing_certificate_sha256=SIGNER)
    check(all(record.get(k) == v for k, v in meta.items()), "CI source mismatch")
    check(record["windows_sha256"] == win["sha256"], "Installer differs from CI")
    check(record["model_inputs"] == PINS and record["windows_signed"] is False, "CI inputs changed")
    run = record["run_id"]
    check(isinstance(run, str) and run.isdigit(), "Invalid run ID")
    attempt = record["run_attempt"]
    check(isinstance(attempt, str) and attempt.isdigit(), "Invalid run attempt")
    return dict(meta, artifacts=[phone, win], run_id=run, run_attempt=attempt,
                build_url=f"{SOURCE}/actions/runs/{run}/attempts/{attempt}",
                model=dict(base_sha256=PINS[BASE], adapter_sha256=PINS[ADAPTER]),
                apk_payload_sha256=record["apk_payload_sha256"])


def sums(manifest):
    return "".join(f"{entry['sha256']}  {entry['name']}\n" for entry in manifest["artifacts"])


def verify(folder, meta, record=None, create=False):
    path = folder / "release.json"
    version = meta["version"]
    exe, apk = names(version)
    if record is None:
        check(not create and meta["source_commit"] == LEGACY and version == "0.4.5"
              and digest(path) == LEGACY_MANIFEST, "A verified CI build record is required")
        manifest = read(path)
        for item in manifest["artifacts"]:
            file = folder / item["name"]
            check(file.stat().st_size == item["bytes"] and digest(file) == item["sha256"],
                  "Legacy artifact mismatch")
    else:
        manifest = metadata(folder, meta, record)
        if not create:
            check(read(path) == manifest, "Release metadata mismatch")
    if not create:
        check((folder / "SHA256SUMS.txt").read_text(encoding="utf-8") == sums(manifest),
              "Checksum list mismatch")
    windows(folder / exe, version, inspect=False)
    payload = android(folder / apk, version, meta["version_code"], True)
    if record is not None:
        check(payload == record["apk_payload_sha256"], "Signed APK contents differ from CI")
    if create:
        write(path, manifest)
        (folder / "SHA256SUMS.txt").write_text(sums(manifest), encoding="utf-8", newline="\n")
    print("Verified", meta["source_tag"], meta["source_commit"])


def fetch(folder, meta):
    version = meta["version"]
    tag = meta["source_tag"]
    folder.mkdir(parents=True, exist_ok=False)
    with urllib.request.urlopen(f"{API}/releases/tags/{tag}", timeout=60) as response:
        release = json.load(response)
    expected = {*names(version), "SHA256SUMS.txt", "release.json"}
    check(not release["draft"] and release["tag_name"] == tag and len(release["assets"]) == 4
          and {a["name"] for a in release["assets"]} == expected, "Incomplete release")
    for item in release["assets"]:
        name = item["name"]
        url = f"{SOURCE}/releases/download/{tag}/{name}"
        check(item["browser_download_url"] == url and item["state"] == "uploaded", "Invalid asset")
        with urllib.request.urlopen(url, timeout=180) as response, (folder / name).open("xb") as out:
            shutil.copyfileobj(response, out, 1 << 20)
        check(item["digest"] == "sha256:" + digest(folder / name)
              and item["size"] == (folder / name).stat().st_size, f"Download mismatch: {name}")
    if meta["source_commit"] != LEGACY:
        manifest = read(folder / "release.json")
        run, attempt = manifest["run_id"], manifest["run_attempt"]
        check(isinstance(run, str) and run.isdigit(), "Invalid build ID")
        check(isinstance(attempt, str) and attempt.isdigit(), "Invalid run attempt")
        with urllib.request.urlopen(f"{API}/actions/runs/{run}/attempts/{attempt}", timeout=60) as response:
            validate_run(json.load(response), meta, run, attempt)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"run={run}", file=output)
            print(f"attempt={attempt}", file=output)


def validate_run(result, meta, run, attempt):
    check(str(result["id"]) == run and str(result["run_attempt"]) == attempt
          and result["repository"]["full_name"] == REPO
          and result["head_repository"]["full_name"] == REPO
          and result["head_sha"] == meta["source_commit"]
          and result["path"] == ".github/workflows/build.yml"
          and result["event"] in {"workflow_dispatch", "push"}
          and result["head_branch"] in {"main", meta["source_tag"]}
          and result["conclusion"] == "success", "Untrusted workflow run")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "build", "fetch", "verify", "manifest"])
    parser.add_argument("--folder", type=Path, default=Path("dist"))
    parser.add_argument("--record", type=Path)
    parser.add_argument("--tag")
    parser.add_argument("--commit", default=os.environ.get("GITHUB_SHA"))
    args = parser.parse_args()
    if args.command == "check":
        print(versions(args.tag))
    else:
        meta = identity(args.commit or subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True).strip(), args.tag)
        if args.command == "build":
            build(args.folder, meta, os.environ["GITHUB_RUN_ID"])
        elif args.command == "fetch":
            fetch(args.folder, meta)
        else:
            verify(args.folder, meta, read(args.record) if args.record else None,
                   create=args.command == "manifest")
