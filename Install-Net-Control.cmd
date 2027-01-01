@echo off
setlocal
set "NETCONTROL_SETUP_SCRIPT=%~f0"
set "NETCONTROL_SETUP_MODE=%~1"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -Command "$source = [IO.File]::ReadAllText($env:NETCONTROL_SETUP_SCRIPT); & ([scriptblock]::Create(($source -split '(?m)^# Net Control setup\r?$', 2)[1]))"
set "SETUP_EXIT=%ERRORLEVEL%"
if not "%SETUP_EXIT%"=="0" if /i not "%~1"=="--check-install" pause
exit /b %SETUP_EXIT%
# Net Control setup
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$env:GIT_TERMINAL_PROMPT = '0'
$env:GCM_INTERACTIVE = 'Never'
$checkOnly = $env:NETCONTROL_SETUP_MODE -eq '--check-install'
$origin = 'https://github.com/test3457890/Net-Control-ATC-CTF.git'
$system = Join-Path $env:SystemRoot 'System32'
$install = Join-Path $env:LOCALAPPDATA 'NetControlATC'
if ($env:NETCONTROL_INSTALL_ROOT) { $install = [IO.Path]::GetFullPath($env:NETCONTROL_INSTALL_ROOT) }
$runtime = Join-Path $install 'runtime'
$workstation = Join-Path $install 'workstation'
$git = Join-Path $runtime 'git\cmd\git.exe'
$python = Join-Path $runtime 'python\python.exe'

function Invoke-Checked($command, $arguments) {
    & $command @arguments
    if ($LASTEXITCODE -ne 0) { throw "$(Split-Path $command -Leaf) failed (exit code $LASTEXITCODE)." }
}

function Install-Runtime($name, $exe, $url, $sha256, $archiveName) {
    if (Test-Path -LiteralPath $exe -PathType Leaf) { return }
    Write-Host "Installing private $name runtime..."
    $archive = Join-Path $stage $archiveName
    Invoke-Checked (Join-Path $system 'curl.exe') @('--fail', '--location', '--silent', '--show-error', '--retry', '2', '--connect-timeout', '20', '--max-time', '300', '--output', $archive, $url)
    $digest = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($archive)
    try { $actual = [BitConverter]::ToString($digest.ComputeHash($stream)).Replace('-', '') }
    finally {
        $stream.Dispose()
        $digest.Dispose()
    }
    if ($actual -ne $sha256) {
        throw "Downloaded $name failed the SHA-256 check."
    }
    $unpacked = $stage
    if ($name -eq 'git') {
        $unpacked = Join-Path $stage $name
        [IO.Directory]::CreateDirectory($unpacked) | Out-Null
    }
    Invoke-Checked (Join-Path $system 'tar.exe') @('-xf', $archive, '--exclude', '*.pdb', '-C', $unpacked)
    [IO.Directory]::Move((Join-Path $stage $name), (Join-Path $runtime $name))
}

$lock = $null
$stage = $null
$status = 0
try {
    if ($env:NETCONTROL_SETUP_MODE -and -not $checkOnly) { throw 'Unknown setup option.' }
    if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -and $env:PROCESSOR_ARCHITEW6432 -ne 'AMD64') {
        throw 'This installer requires x64 Windows 10 or 11.'
    }
    [IO.Directory]::CreateDirectory($runtime) | Out-Null
    $lock = [IO.File]::Open((Join-Path $install 'setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    $stage = Join-Path $install ('setup-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    [IO.Directory]::CreateDirectory($stage) | Out-Null

    Install-Runtime 'git' $git 'https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip' 'e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28' 'git.zip'
    Install-Runtime 'python' $python 'https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.13.18%2B20261211-x86_64-pc-windows-msvc-install_only.tar.gz' 'b2beeb6595d743546592a04c476f80b0f840073c04f281993b07499f7c80fa9e' 'python.tar.gz'
    $env:PATH = (Split-Path -LiteralPath $git) + ';' + $env:PATH

    if (-not (Test-Path -LiteralPath $workstation)) {
        $source = Join-Path $stage 'workstation'
        Invoke-Checked $git @('clone', '--branch', 'main', '--single-branch', '--', $origin, $source)
        [IO.Directory]::Move($source, $workstation)
    }
    if (-not (Test-Path -LiteralPath (Join-Path $workstation '.git') -PathType Container)) {
        throw "The existing folder is not an installed checkout: $workstation"
    }
    $actualOrigin = Invoke-Checked $git @('-C', $workstation, 'config', '--local', '--get', 'remote.origin.url')
    if ($actualOrigin -cne $origin) { throw "The existing workstation has a different Git origin: $workstation" }

    $launcher = Join-Path $workstation 'launch-windows.cmd'
    $ready = Join-Path $install 'installed'
    if (-not (Test-Path -LiteralPath $ready)) {
        Push-Location -LiteralPath $workstation
        try { Invoke-Checked $python @('install\bootstrap.py') }
        finally { Pop-Location }
        Invoke-Checked $launcher @('--check-install')
        [IO.File]::WriteAllText($ready, '')
    } elseif ($checkOnly) {
        Invoke-Checked $launcher @('--check-install')
    }

    if (-not $checkOnly) {
        $programs = [Environment]::GetFolderPath('Programs')
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut((Join-Path $programs 'Net Control ATC CTF.lnk'))
        $shortcut.TargetPath = $launcher
        $shortcut.WorkingDirectory = $workstation
        $shortcut.Arguments = '--start'
        $icon = Join-Path $workstation 'src\netcontrol\server\static\netcontrol-app.ico'
        $shortcut.IconLocation = "$icon,0"
        $shortcut.Save()
        Write-Host 'Installed. Open Net Control ATC CTF from the Start menu.'
        Start-Process -FilePath $launcher -WorkingDirectory $workstation -ArgumentList '--start'
    }
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    [Console]::Error.WriteLine('Setup did not finish. Resolve the error above and run setup again.')
    $status = 1
} finally {
    if ($stage -and (Split-Path -LiteralPath $stage) -eq $install -and (Test-Path -LiteralPath $stage)) {
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
    if ($lock) { $lock.Dispose() }
}
exit $status
