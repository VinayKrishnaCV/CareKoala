# Experimental benchmark only. Windows.Media.Ocr requires package identity for supported deployment.
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.DataWriter,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$asTaskMethod = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and
        $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1' } |
    Select-Object -First 1

function Wait-RecognitionOperation($Operation, [Type]$ResultType) {
    $task = $asTaskMethod.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    if (!$task.Wait(30000)) { throw 'Windows OCR operation timed out' }
    $task.GetAwaiter().GetResult()
}

$language = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages |
    Where-Object { $_.LanguageTag -like 'en-*' } | Select-Object -First 1
if (!$language) { throw 'English OCR language pack unavailable' }
$reader = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if (!$reader) { throw 'Windows OCR unavailable' }
$source = [Console]::OpenStandardInput()
$header = [byte[]]::new(4)
$results = [Collections.Generic.List[object]]::new()
while (($leading = $source.ReadByte()) -ne -1) {
    $header[0] = $leading
    for ($i = 1; $i -lt 4; $i++) {
        $next = $source.ReadByte()
        if ($next -lt 0) { throw 'Truncated header' }
        $header[$i] = $next
    }
    [Array]::Reverse($header)
    $size = [BitConverter]::ToInt32($header, 0)
    if ($size -lt 1 -or $size -gt 15MB) { throw 'Invalid frame size' }
    $bytes = [byte[]]::new($size)
    $offset = 0
    while ($offset -lt $size) {
        $n = $source.Read($bytes, $offset, $size - $offset)
        if (!$n) { throw 'Truncated frame' }
        $offset += $n
    }
    $stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
    $writer = [Windows.Storage.Streams.DataWriter]::new($stream)
    $bitmap = $null
    try {
        $writer.WriteBytes($bytes)
        $null = Wait-RecognitionOperation $writer.StoreAsync() ([uint32])
        $null = $writer.DetachStream()
        $stream.Seek(0)
        $decoder = Wait-RecognitionOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Wait-RecognitionOperation $decoder.GetSoftwareBitmapAsync() ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Wait-RecognitionOperation $reader.RecognizeAsync($bitmap) ([Windows.Media.Ocr.OcrResult])
        $results.Add(@{engine='windows'; lines=@($result.Lines | ForEach-Object { @{text=$_.Text} })})
    } finally {
        if ($bitmap) { $bitmap.Dispose() }
        $writer.Dispose()
        $stream.Dispose()
    }
}
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
ConvertTo-Json -InputObject $results.ToArray() -Depth 5 -Compress
