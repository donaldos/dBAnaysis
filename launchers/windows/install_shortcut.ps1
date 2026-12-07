# Creates dbmeter shortcuts (desktop and Start menu) that start the GUI with the app icon.
#   powershell -ExecutionPolicy Bypass -File launchers\windows\install_shortcut.ps1
# Remove: delete "dbmeter.lnk" from the desktop and the Start menu Programs folder.
$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = (Resolve-Path (Join-Path $here '..\..')).Path
$vbs = Join-Path $here 'dbmeter.vbs'
$ico = Join-Path $here 'dbmeter.ico'
$wscript = Join-Path $env:WINDIR 'System32\wscript.exe'

$targets = @(
    [Environment]::GetFolderPath('Desktop'),
    (Join-Path ([Environment]::GetFolderPath('StartMenu')) 'Programs')
)

$shell = New-Object -ComObject WScript.Shell
foreach ($dir in $targets) {
    $path = Join-Path $dir 'dbmeter.lnk'
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $wscript
    $lnk.Arguments = '"' + $vbs + '"'
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = "$ico,0"
    $lnk.Description = 'dbmeter - sound level meter'
    $lnk.Save()
    Write-Host "Created: $path"
}
