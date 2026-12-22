$ErrorActionPreference = 'Stop'
$folder = Join-Path $env:RUNNER_TEMP 'guardian-gradle'
New-Item -ItemType Directory -Path $folder | Out-Null
$zip = Join-Path $folder 'gradle.zip'
Invoke-WebRequest 'https://services.gradle.org/distributions/gradle-8.13-bin.zip' -OutFile $zip
if ((Get-FileHash -LiteralPath $zip).Hash -ne '20f1b1176237254a6fc204d8434196fa11a4cfb387567519c61556e8710aed78') {
    throw 'Gradle distribution checksum mismatch'
}
Expand-Archive -LiteralPath $zip -DestinationPath $folder
$env:CAREKOALA_SIGNING_PROPERTIES = Join-Path $folder 'no-signing.properties'
if (Test-Path -LiteralPath $env:CAREKOALA_SIGNING_PROPERTIES) { throw 'Unexpected signing file' }
& "$folder\gradle-8.13\bin\gradle.bat" -p guardian-android --no-daemon --init-script (Resolve-Path 'ci/inventory.gradle').Path :app:testDebugUnitTest :app:lintDebug :app:assembleRelease :app:runtimeInventory
if ($LASTEXITCODE) { exit $LASTEXITCODE }
if (!(Test-Path 'guardian-android/app/build/outputs/apk/release/app-release-unsigned.apk')) {
    throw 'Missing unsigned release APK'
}
$aapt = Join-Path $env:ANDROID_HOME 'build-tools/35.0.0/aapt.exe'
$apk = 'guardian-android/app/build/outputs/apk/release/app-release-unsigned.apk'
$manifest = & $aapt dump xmltree $apk AndroidManifest.xml
if ($LASTEXITCODE) { throw 'Cannot read packaged Guardian manifest' }
foreach ($flag in 'allowBackup','fullBackupContent','usesCleartextTraffic') {
    if (!($manifest -match "android:$flag\(0x[0-9a-f]+\)=\(type 0x12\)0x0$")) {
        throw "Guardian release must disable $flag"
    }
}
if (!($manifest -match 'android:dataExtractionRules\(0x[0-9a-f]+\)=@0x[0-9a-f]+')) {
    throw 'Missing Guardian backup exclusions'
}
