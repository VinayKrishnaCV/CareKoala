# Code signing policy

## Current status

The [official download page](https://github.com/VinayKrishnaCV/CareKoala/releases) is the only release channel covered by this policy.

| Package | What to expect |
| --- | --- |
| CareKoala for Windows | The NSIS installer is unsigned. Windows may show an unknown publisher. No Windows certificate or signing service has been approved. |
| Guardian for Android | Release APKs use the existing Guardian certificate. Its SHA-256 fingerprint is `77a4153a1d15f89ccf5aac51df6e7a9657002344a655fe05a40fce87f2040730`. |
| GitHub Actions candidates | Unsigned files for maintainers. Do not distribute or install these as official releases. |

A checksum detects changed bytes. It cannot establish who published a file if the same person can replace the download and its checksum. Check the repository, commit and build record as well. Do not disable Windows security or install a custom root certificate to run CareKoala.

## Who approves a release

- Contributors propose source, workflow, dependency and build-input changes through review.
- Maintainers with write access review changes, including updates to pinned hashes, installer behavior, network access and model redistribution terms. A second maintainer should review signing and verification changes.
- The repository owner or a designated release maintainer reviews the exact commit, successful checks and candidate hashes before approving a release. Record the approval and build link in the release notes. Do not approve a release from an unreviewed fork or a failed run.
- The Android key holder signs the reviewed APK locally. Signing passwords, keys, pairing data and user screenshots must stay out of Git, Actions logs and artifacts. Use multifactor authentication on accounts with release access.

Builds and audits have read-only access to repository contents. CodeQL can write scanning results. A separate job can attest unsigned build candidates and inventories on a version tag or manual main build. That job has no source checkout or application signing keys. The workflows cannot sign the applications, create tags, publish release assets or modify repository settings. A failed post-publication check requires maintainer action. See the [release procedure](ci/README.md).

## How to check a download

Download the package, `release.json` and `SHA256SUMS.txt` from the same release. In PowerShell, use the version you downloaded.

```powershell
Get-FileHash .\CareKoala-Setup-0.4.5-x64.exe -Algorithm SHA256
Get-AuthenticodeSignature .\CareKoala-Setup-0.4.5-x64.exe
Get-FileHash .\CareKoala-Guardian-0.4.5.apk -Algorithm SHA256
apksigner verify --verbose --print-certs .\CareKoala-Guardian-0.4.5.apk
```

Compare the file hashes with both published records. The Android SDK provides `apksigner`. Require a successful signature check and the fingerprint above. For releases using the new workflow, open the build link in the manifest and confirm the run succeeded on the tag’s commit. Version 0.4.5 predates this workflow.

## Signing readiness

[OSSign](https://ossign.org/) has no role in current releases. Before applying, review its current intake status, project and maintainer history, community usage, publicly reviewable build inputs and availability of the source for bundled software. Document the separate Llama license, third-party runtime binaries and Microsoft redistributable. Obtain confirmation from the provider before claiming eligibility.

If accepted, review the service integration separately. Require explicit approval for each signing request, restrict it to reviewed CareKoala binaries and verify the returned certificate, timestamp and signed contents. Update the release verifier and publish the expected Windows identity before distributing a signed installer. The current verifier rejects a changed or unexpectedly signed installer.

## Privacy and incident response

Screen images and recognized text stay on the PC. Pairing and remote check-ins use encrypted messages through ntfy.sh. The relay can see routing and timing metadata. Domain protection requires administrator approval and retrieves a third-party blocklist. See [privacy and security](README.md#privacy-and-security) and [domain protection](<boundary-ml 5/electron-app/DOMAIN-PROTECTION.md>).

If verification fails, stop distribution. Report the tag, filename, expected hash and observed error to the repository maintainers. Never post keys or personal content. Maintainers should withdraw affected downloads, preserve audit evidence, investigate the build and signing accounts, notify users, and issue a new version after review. Do not silently replace an existing release.
