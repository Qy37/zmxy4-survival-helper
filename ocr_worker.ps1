# Local Windows OCR. Standard input/output only; no screenshot files or network.
$ErrorActionPreference='Stop'
[Console]::InputEncoding=[Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.DataWriter,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$generic=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Await($operation,[type]$resultType) {
    $method=$generic.MakeGenericMethod($resultType)
    $task=$method.Invoke($null,@($operation))
    $task.Wait()
    return $task.Result
}
$language=[Windows.Globalization.Language]::new('zh-Hans-CN')
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if ($null -eq $engine) { [Console]::WriteLine('{"error":"Chinese OCR unavailable"}');exit 2 }
$english=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US'))
if ($null -eq $english) { [Console]::WriteLine('{"error":"English OCR unavailable"}');exit 2 }
function Read-Image([string]$encoded,$useEngine,[bool]$includeBoxes=$false) {
    $stream=[Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
    $writer=$null; $bitmap=$null; $converted=$null
    try {
        $writer=[Windows.Storage.Streams.DataWriter]::new($stream)
        $writer.WriteBytes([Convert]::FromBase64String($encoded))
        $null=Await ($writer.StoreAsync()) ([uint32])
        $null=$writer.DetachStream()
        $stream.Seek(0)
        $decoder=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap=Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $converted=[Windows.Graphics.Imaging.SoftwareBitmap]::Convert($bitmap,[Windows.Graphics.Imaging.BitmapPixelFormat,Windows.Graphics.Imaging,ContentType=WindowsRuntime]::Bgra8)
        $result=Await ($useEngine.RecognizeAsync($converted)) ([Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime])
        if ($includeBoxes) {
            $rows=@(foreach($line in $result.Lines) {
                if ($line.Words.Count -eq 0) { continue }
                $left=[double]::PositiveInfinity;$top=[double]::PositiveInfinity
                $right=0.0;$bottom=0.0
                foreach($word in $line.Words) {
                    $r=$word.BoundingRect
                    $left=[Math]::Min($left,[double]$r.X);$top=[Math]::Min($top,[double]$r.Y)
                    $right=[Math]::Max($right,[double]($r.X+$r.Width));$bottom=[Math]::Max($bottom,[double]($r.Y+$r.Height))
                }
                [pscustomobject]@{text=[string]$line.Text;rect=@($left,$top,($right-$left),($bottom-$top))}
            })
            return [pscustomobject]@{text=[string]$result.Text;lines=$rows}
        }
        return [string]$result.Text
    } finally {
        if($null -ne $converted){$converted.Dispose()}
        if($null -ne $bitmap){$bitmap.Dispose()}
        if($null -ne $writer){$writer.Dispose()}
        $stream.Dispose()
    }
}
[Console]::WriteLine('{"ready":true}')
while($null -ne ($line=[Console]::ReadLine())) {
    try {
        $req=ConvertFrom-Json $line
        $answers=@(for($i=0;$i -lt $req.images.Count;$i++){
            $use=$engine
            if($req.languages -and $req.languages[$i] -eq "en"){$use=$english}
            Read-Image $req.images[$i] $use ([bool]$req.boxes)
        })
        if($req.boxes){[Console]::WriteLine((ConvertTo-Json -Depth 7 -Compress -InputObject @{boxes=$answers}))}else{[Console]::WriteLine((ConvertTo-Json -Compress -InputObject @{texts=$answers}))}
    } catch {
        [Console]::WriteLine((ConvertTo-Json -Compress -InputObject @{error=$_.Exception.Message}))
    }
}
