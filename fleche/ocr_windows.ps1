# OCR Windows intégré (Windows.Media.Ocr) — aucun logiciel à installer.
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -File ocr_windows.ps1 <image.png> [-Json]
# Écrit le texte reconnu (une ligne par ligne détectée) sur la sortie standard, en UTF-8.
# -Json : une liste [{text, x1, y1, x2, y2}] avec la position de chaque ligne.
# -Server : reste ouvert ; lit un chemin d'image par ligne sur l'entrée standard et répond
#           une ligne JSON par image (évite ~0,4 s de démarrage de PowerShell à chaque lecture).
param([string]$Path, [switch]$Json, [switch]$Server)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Console]::InputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$type) {
    $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
    $t.Wait() | Out-Null
    $t.Result
}

$engine = $null
foreach ($tag in 'en-US', 'en-GB', 'fr-FR') {
    $lang = New-Object Windows.Globalization.Language $tag
    if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang); break }
}
if ($null -eq $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if ($null -eq $engine) { throw "Aucune langue OCR Windows installée" }

function Read-Image([string]$p) {
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Resolve-Path $p).Path)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    try {
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    } finally { $stream.Dispose() }
}

function Format-Json($result) {
    # une entrée par ligne : texte + boîte englobante (pixels de l'image)
    $out = foreach ($line in $result.Lines) {
        $r = $line.Words | ForEach-Object { $_.BoundingRect }
        $x1 = ($r | Measure-Object X -Minimum).Minimum
        $y1 = ($r | Measure-Object Y -Minimum).Minimum
        $x2 = ($r | ForEach-Object { $_.X + $_.Width } | Measure-Object -Maximum).Maximum
        $y2 = ($r | ForEach-Object { $_.Y + $_.Height } | Measure-Object -Maximum).Maximum
        [pscustomobject]@{ text = $line.Text; x1 = $x1; y1 = $y1; x2 = $x2; y2 = $y2 }
    }
    ConvertTo-Json -InputObject @($out) -Compress
}

if ($Server) {
    while ($null -ne ($p = [Console]::In.ReadLine())) {
        if (-not $p.Trim()) { continue }
        try { $j = Format-Json (Read-Image $p.Trim()) }
        catch { $j = ConvertTo-Json -InputObject @{ error = "$_" } -Compress }
        [Console]::Out.WriteLine($j)
        [Console]::Out.Flush()
    }
    exit 0
}

$result = Read-Image $Path
if ($Json) {
    Format-Json $result
} else {
    foreach ($line in $result.Lines) { $line.Text }
}
