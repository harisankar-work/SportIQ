# Converts a video to an H.264 MP4 with the converter built into Windows (no download needed).
# Used by render_tracking_video.py when ffmpeg is not installed. Run with Windows PowerShell 5.1.
param([Parameter(Mandatory)][string]$Source, [Parameter(Mandatory)][string]$Target,
      [int]$Width = 1920, [int]$Height = 1080, [int]$Bitrate = 12000000)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
foreach ($t in "Windows.Storage.StorageFile,Windows.Storage", "Windows.Storage.StorageFolder,Windows.Storage",
        "Windows.Media.Transcoding.MediaTranscoder,Windows.Media.Transcoding",
        "Windows.Media.MediaProperties.MediaEncodingProfile,Windows.Media.MediaProperties") {
    [void][Type]::GetType("$t,ContentType=WindowsRuntime", $true)
}
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 }
$asResult = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$asProgress = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncActionWithProgress`1' } | Select-Object -First 1
function Wait-Result($Operation, [Type]$Type) {
    $task = $asResult.MakeGenericMethod($Type).Invoke($null, @($Operation)); $task.Wait(); $task.Result
}
$file = [Windows.Storage.StorageFile]
$in = Wait-Result ($file::GetFileFromPathAsync((Resolve-Path -LiteralPath $Source).Path)) $file
$folder = Wait-Result ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync((Resolve-Path -LiteralPath (Split-Path -Parent $Target)).Path)) ([Windows.Storage.StorageFolder])
$out = Wait-Result ($folder.CreateFileAsync((Split-Path -Leaf $Target), [Windows.Storage.CreationCollisionOption]::ReplaceExisting)) $file
$mp = [Windows.Media.MediaProperties.MediaEncodingProfile]
$prof = $mp::CreateMp4([Windows.Media.MediaProperties.VideoEncodingQuality]::HD1080p)
$prof.Audio = $null
$prof.Video.Width = $Width; $prof.Video.Height = $Height; $prof.Video.Bitrate = $Bitrate
$prof.Video.FrameRate.Numerator = 25; $prof.Video.FrameRate.Denominator = 1
$coder = [Windows.Media.Transcoding.MediaTranscoder]::new()
$job = Wait-Result ($coder.PrepareFileTranscodeAsync($in, $out, $prof)) ([Windows.Media.Transcoding.PrepareTranscodeResult])
if (-not $job.CanTranscode) { throw "Windows cannot convert this file: $($job.FailureReason)" }
$asProgress.MakeGenericMethod([double]).Invoke($null, @($job.TranscodeAsync())).Wait()
