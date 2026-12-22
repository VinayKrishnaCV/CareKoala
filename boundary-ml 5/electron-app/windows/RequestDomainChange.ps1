param(
    [Parameter(Mandatory)]
    [ValidateSet('Enable', 'Update', 'Disable')]
    [string]$Mode
)
$ErrorActionPreference = 'Stop'
$helper = Join-Path $PSScriptRoot 'DomainProtection.ps1'
$arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" -Mode {1}' -f $helper, $Mode
$process = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList $arguments
exit $process.ExitCode
