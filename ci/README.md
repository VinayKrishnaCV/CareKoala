# Release builds and verification

[Code signing policy](../CODE_SIGNING.md) · [Build workflow](../.github/workflows/build.yml) · [Release audit](../.github/workflows/verify.yml)

## What runs

| Event | Checks and outputs |
| --- | --- |
| Pull request or push to main | Check versions, run verification tests, backend and Electron tests, exercise the desktop with synthetic data, lint Guardian, run its tests and build an unsigned release APK. |
| Version tag or manual build | All checks above, then package the Windows x64 installer, run offline OCR and model checks, inspect the installer and APK, and retain unsigned candidates and a build record. |
| Published GitHub release or manual audit | Download the four public files without executing them. Verify GitHub digests, published checksums, tag, commit, build run and attempt, Windows identity, Android payload and production signing certificate. |

The hosted builds use Windows Server 2025, CPython 3.12.10, Node 22, JDK 21, Android SDK 35 and Gradle 8.13. No application signing credentials or repository content write permissions are required. A failed publication audit reports a failure after publication. It cannot block or withdraw the release. Run the preflight before publishing.

## Source and dependency checks

[Source security](../.github/workflows/security.yml) runs CodeQL for Actions, JavaScript/TypeScript, Python and Java, plus a redacted Gitleaks scan of commits reachable from HEAD. The 11 entries in `.gitleaksignore` identify ten fixed protocol test values and one README protocol label by commit, path, rule and line. Review new matches individually. Never exclude whole fixture directories.

Dependabot checks the desktop, Python, Gradle and Actions manifests weekly. Review updates against the Windows hash pins before merging. On GitHub, check the repository's native secret scanning and push protection settings separately. Use advanced CodeQL setup for this workflow and require the checks in repository rules after a successful run.

Full builds include CycloneDX files under `inventory/` for production npm dependencies, resolved Guardian release modules and the pinned Python build inputs. The Python list includes test tools. Model files, Electron itself, Python itself and native runtime binaries are outside these inventories. Keep the build record and bootstrap hashes with them.

For version tags and manual builds of main, a separate GitHub job records provenance for the installer, unsigned APK, build record and inventories. It has OIDC, attestation and artifact metadata permissions. Verify each downloaded candidate using `gh attestation verify FILE --repo VinayKrishnaCV/CareKoala` and compare the source revision with the reviewed commit. Signing the APK changes its bytes. Use the release audit below to compare the signed payload with the unsigned candidate.

## Build inputs

- GitHub Actions use full commit IDs. Review updates to these pins and the scripts with the same care as application changes.
- The Windows Python locks cover 64-bit CPython 3.12 wheels. Update both lock files together and validate from a fresh environment with pip's `--require-hashes`. The desktop uses `npm ci` with its checked-in lock. The Guardian script checks the Gradle archive against its pinned SHA-256 before extraction.
- The repository excludes model weights and offline data. [windows_inputs.py](windows_inputs.py) checks the complete [v0.4.5 installer](https://github.com/VinayKrishnaCV/CareKoala/releases/tag/v0.4.5) against its pinned hash before reading the embedded archive. It checks each selected file again before staging. The allowlist covers the Llama base, V5 Protect adapter, two EasyOCR weights, notices and the Visual C++ redistributable. The old application, backend, Python interpreter and JavaScript are never used as build inputs. llama.cpp comes from its separately verified upstream b11036 archive.
- This is a source build of the apps with prebuilt third-party and model inputs. It does not retrain the adapter, rebuild upstream dependencies or promise identical bytes across independent builds. If the bootstrap release disappears, the job fails. Replace it only with reviewed, publicly accessible inputs and update pins, notices and tests together.
- Release artifacts contain unsigned software. The build record links the commit and workflow attempt to the installer hash, unsigned APK hash, APK payload digest and bundled data hashes. The APK payload digest covers sorted uncompressed ZIP entry names and hashes, excluding JAR signature metadata. Android signing is verified separately.

## Prepare a release

1. Review the [policy](../CODE_SIGNING.md). Update both npm version entries, the lockfile, Android version name and increasing version code, changelog and download links. Require a reviewed commit on main. Protect the release tags and require review of workflow changes in repository settings.
2. On the approved commit, run **Build CareKoala** on main or create the matching version tag after approval. Confirm all steps succeeded. Use the exact commit that will be tagged. Only successful runs from this repository on main or the matching tag are accepted. Do not substitute packages from a separate local build.
3. Download `candidates-RUN-ATTEMPT` and `build-record-RUN-ATTEMPT` from that run. Compare both copies of `build.json`. Check the commit and both file hashes. Save the independent build record with release evidence. Candidate retention is seven days and build record retention is 90 days, subject to repository limits. Re-running the workflow creates a new attempt.
4. Put the unchanged installer in a clean local release directory outside Git. Have the Android key holder sign the exact unsigned APK using Android SDK `apksigner` and the existing keystore. Use interactive password prompts. Keep the unsigned input and signing materials outside the release directory. Name the signed copy `CareKoala-Guardian-VERSION.apk`.
5. Run the following from a clean checkout of the approved commit using Python 3.12, PowerShell 7, JDK 21 and Android build tools 35.0.0. Set `JAVA_HOME` and `ANDROID_HOME` first. Replace the two example directory paths with your local paths.

```powershell
$record = 'C:\ReleaseReview\evidence\build.json'
$folder = 'C:\ReleaseReview\publish'
$sha = git rev-parse HEAD
$tag = 'v' + (Get-Content -Raw 'boundary-ml 5/electron-app/package.json' | ConvertFrom-Json).version
python ci/release.py manifest --record $record --folder $folder --tag $tag --commit $sha
if ($LASTEXITCODE) { throw 'Preflight failed' }
python ci/release.py verify --record $record --folder $folder --tag $tag --commit $sha
if ($LASTEXITCODE) { throw 'Verification failed' }
```

6. Review the candidate on supported devices. Include the workflow URL, commit, approval and [code signing policy](../CODE_SIGNING.md) in the release notes. With explicit publication approval, attach exactly the Windows installer, signed APK, `release.json` and `SHA256SUMS.txt` to the matching GitHub release. Publish through the maintainer account. Check the **Verify published release** result.
7. If the audit fails, follow the incident procedure in the policy. A missing or expired CI record fails verification. For later offline checks use the independently archived record with the matching checkout. Never regenerate the trusted record from published files.

## Local checks

Run `python -m unittest discover -s ci -v` and `python ci/release.py check` from the repository root. The workflow describes the complete build sequence. A local bootstrap can use `python ci/windows_inputs.py --installer PATH` to supply the original v0.4.5 file instead of downloading it. Use a fresh checkout and an empty staging directory.

For a manual hosted audit select the checkout containing the matching package versions and supply the published tag. The workflow resolves the tag to a commit. Version 0.4.5 is the sole pre-workflow exception. Its exact release commit and SHA-256 of the original manifest are pinned. Earlier releases have no build record and are unsupported.

A local historical audit accepts a directory containing the original four downloads.

```powershell
python ci/release.py verify --folder C:\ReleaseReview\v0.4.5 --tag v0.4.5 --commit 8237b7be259bcb1eac76cae036c0dbb87dc47115
```

## Before an OSSign application

Keep evidence from public runs, document usage and maintenance, and review [OSSign's intake criteria](https://ossign.org/) again. The repository began on September 18, 2026. Six months of continuous project activity could first be demonstrated on March 18, 2027. Account and organization history, community usage, bundled inputs and provider review remain separate considerations. Ask the provider to assess the model and redistributable licensing. No provider token, account enrollment or automated signing step is configured.
