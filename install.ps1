# One-command installer for Sneck, formerly Jackfield and Skills Manager, Windows.
# PyPI package: sneck. Releases up to 1.0.2 are called skill-control-plane; an
# install of that name is replaced, never left beside the new one.
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/udayvarmora07/sneck/main/install.ps1 | iex"
#
# With options:
#
#   & ([scriptblock]::Create((irm https://raw.githubusercontent.com/udayvarmora07/sneck/main/install.ps1))) -WithTiktoken
#
# Order of preference: an existing installation (our marked or legacy virtual
# environment, then uv, then pipx), otherwise `uv tool install`, then
# `pipx install`, then a private virtual environment under
# %LOCALAPPDATA%\sneck-app\venv using a Python >= 3.11. When no
# suitable Python is found it downloads a private CPython (about 20-32 MB,
# SHA-256 checked) into %LOCALAPPDATA%\sneck-app\python. An install that already
# lives in %LOCALAPPDATA%\skill-control-plane stays there.
#
# It also creates a `sneck` alias beside `skills-mgr` when the installed
# release does not ship a `sneck` command yet.
#
# It never edits your PATH or profile, downloads another installer (it may
# download Python itself), or touches your skills or the manager's data
# directory. Uninstall leaves that data alone.

[CmdletBinding()]
param(
    [string]$Method = $env:SKILLS_MGR_INSTALL_METHOD,
    [string]$Version = '',
    [switch]$Source,
    [string]$From = '',
    [switch]$WithTiktoken,
    [string]$Prefix = $env:SKILLS_MGR_INSTALL_PREFIX,
    [switch]$DryRun,
    [switch]$Uninstall,
    [switch]$Help
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3

$NewDist = 'sneck'
# Releases up to 1.0.2.
$OldDist = 'skill-control-plane'
$Dist = $NewDist
$OtherDist = $OldDist
$Command = 'skills-mgr'
$Sneck = 'sneck'
$LegacyCommand = 'jackfield'
$SourceArchive = 'https://github.com/udayvarmora07/sneck/archive/refs/heads/main.tar.gz'
# Ownership records already on users' disks. Changing them would orphan them.
$VenvOwner = "skill-control-plane venv 1`n"
$PythonOwner = "skill-control-plane python 1`n"
$PythonVersion = '3.13.18'
$PythonRelease = '20261215'
$PythonBaseUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/$PythonRelease/cpython-$PythonVersion%2B$PythonRelease"
$AliasComment = '@rem Created by the Sneck installer.'
$SneckAliasContent = $AliasComment + "`r`n" + '@"%~dp0skills-mgr.exe" %*' + "`r`n"
$PythonHashes = @{
    'aarch64-apple-darwin' = 'd48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8'
    'x86_64-apple-darwin' = 'f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0'
    'aarch64-unknown-linux-gnu' = '6ba18019c976442543df14609e3c8d32943a85dff417900cea3fc9290a61748d'
    'x86_64-unknown-linux-gnu' = 'ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7'
    'aarch64-unknown-linux-musl' = '4e693dc43ad086c61369faea8cb04d71fd146bf0b1b886a65f74ad26910046a8'
    'x86_64-unknown-linux-musl' = 'f093e613b828749f8c2bfc7eee4196a0bb1f45604f505d98a48ebe1d4d536f1d'
    'aarch64-pc-windows-msvc' = '5c4f730b340221d5513ca9f6490d85e987b7ea295287534bd03a5b4712e0b6db'
    'x86_64-pc-windows-msvc' = '8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932'
    'i686-pc-windows-msvc' = '11d7d3466da93ecad087bf3a4ea53d3038d28a80a211f7e922526c99300e697b'
}

function Say([string]$Text) { Write-Host "sneck install: $Text" }
function Fail([string]$Text) { throw "sneck install: error: $Text" }
function Have([string]$Name) { [bool](Get-Command $Name -ErrorAction SilentlyContinue) }

function Escape-PsDouble([string]$Text) {
    return $Text.Replace('`', '``').Replace('$', '`$').Replace('"', '`"')
}

function Invoke-Step {
    param([string]$Exe, [string[]]$Arguments, [string]$What = '')
    Write-Host ('+ ' + (@($Exe) + $Arguments -join ' '))
    if (-not $DryRun) {
        $global:LASTEXITCODE = 0
        & $Exe @Arguments
        $status = $LASTEXITCODE
        if ($status -ne 0) {
            if ($What) { Fail-Step $What $status }
            else { Fail "'$Exe' exited with code $status" }
        }
    }
}

function Test-PreviousVersion {
    if ($Method -eq 'venv') {
        $bin = Get-VenvBin $Prefix
        $candidate = Get-Exe $bin $Command
        if (-not (Test-PlainFile $candidate)) { return $false }
        $ErrorActionPreference = 'Continue'
        & $candidate --version 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    }
    if ($Method -eq 'uv' -or $Method -eq 'pipx') {
        if (-not $MethodBin) { return $false }
        $candidate = Get-Exe $MethodBin $Command
        if (-not (Test-PlainFile $candidate)) { return $false }
        $ErrorActionPreference = 'Continue'
        & $candidate --version 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    }
    return $false
}

function Fail-Step([string]$What, [int]$Status) {
    $lines = @("$What failed (exit status $Status).")
    if (Test-PreviousVersion) { $lines += 'the previous version is still installed.' }
    $lines += 'run the same command again to retry. If this machine is offline or needs a proxy, check your network settings. On Windows, close any running Sneck window first.'
    Fail ($lines -join "`nsneck install: ")
}

function Test-MacOsPythonBlocked([string]$Path) {
    $isMac = $false
    $flag = Get-Variable -Name IsMacOS -ValueOnly -ErrorAction SilentlyContinue
    if ($flag -eq $true) { $isMac = $true }
    if (-not $isMac) {
        if ([System.Environment]::OSVersion.Platform.ToString() -eq 'Unix' -and (Have 'sw_vers')) { $isMac = $true }
    }
    if (-not $isMac) { return $false }
    if ($Path -ne '/usr/bin/python3') { return $false }
    $ErrorActionPreference = 'Continue'
    & xcode-select -p 2>$null | Out-Null
    return ($LASTEXITCODE -ne 0)
}

function Find-Python {
    # Windows PowerShell 5.1 turns redirected native stderr into an error
    # record; under 'Stop' that would abort the probe instead of skipping it.
    $ErrorActionPreference = 'Continue'
    $check = 'import sys, ensurepip, venv, ssl, sqlite3; sys.exit(sys.version_info < (3, 11))'
    if (Have 'py') {
        foreach ($v in '3.14', '3.13', '3.12', '3.11') {
            & py "-$v" -c $check 2>$null
            if ($LASTEXITCODE -eq 0) {
                return (& py "-$v" -c 'import sys; print(sys.executable)').Trim()
            }
        }
    }
    foreach ($name in 'python3', 'python') {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) {
            if (Test-MacOsPythonBlocked $cmd.Source) { continue }
            & $cmd.Source -c $check 2>$null
            if ($LASTEXITCODE -eq 0) { return $cmd.Source }
        }
    }
    return $null
}

function Get-PythonTriple {
    if ($env:OS -eq 'Windows_NT') {
        $arch = $env:PROCESSOR_ARCHITEW6432
        if (-not $arch) { $arch = $env:PROCESSOR_ARCHITECTURE }
        if ($arch -eq 'AMD64') { return 'x86_64-pc-windows-msvc' }
        if ($arch -eq 'ARM64') { return 'aarch64-pc-windows-msvc' }
        if ($arch -eq 'x86') { return 'i686-pc-windows-msvc' }
        return $null
    }
    $os = (& uname -s 2>$null)
    $arch = (& uname -m 2>$null)
    if ($os -eq 'Darwin') {
        if ($arch -eq 'arm64' -or $arch -eq 'aarch64') { return 'aarch64-apple-darwin' }
        if ($arch -eq 'x86_64') { return 'x86_64-apple-darwin' }
        return $null
    }
    if ($os -eq 'Linux') {
        if ($arch -eq 'x86_64' -or $arch -eq 'amd64') { $arch = 'x86_64' }
        elseif ($arch -eq 'aarch64' -or $arch -eq 'arm64') { $arch = 'aarch64' }
        else { return $null }
        $libc = 'gnu'
        if ((Test-Path -LiteralPath '/lib/ld-musl-x86_64.so.1') -or (Test-Path -LiteralPath '/lib/ld-musl-aarch64.so.1')) {
            $libc = 'musl'
        }
        return "$arch-unknown-linux-$libc"
    }
    return $null
}

function Get-DownloadedPythonExe([string]$Root) {
    if ($env:OS -eq 'Windows_NT') { return (Join-Path $Root 'python.exe') }
    return (Join-Path (Join-Path $Root 'bin') 'python3')
}

function Test-PythonMarked { return (Test-OwnerRecord $PythonOwnerPath) }

function Test-PythonUsable([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    $ErrorActionPreference = 'Continue'
    try {
        & $Path -c 'import sys, ensurepip, venv, ssl, sqlite3; sys.exit(sys.version_info < (3, 11))' 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Test-OwnerRecord([string]$Path) {
    if (-not (Test-PlainFile $Path)) { return $false }
    if ((Get-PathItem $Path).Length -ne $PythonOwner.Length) { return $false }
    return ([System.IO.File]::ReadAllText($Path) -ceq $PythonOwner)
}

function Get-PythonLeftovers([string]$Parent) {
    # A folder is a leftover only if this script's process number is in its name
    # and that process has ended; a set-aside Python must also carry our record.
    if (-not (Test-Path -LiteralPath $Parent -PathType Container)) { return }
    foreach ($item in (Get-ChildItem -LiteralPath $Parent -Directory -Force -ErrorAction SilentlyContinue)) {
        if ($item.Name -notmatch '^\.python\.sneck-(tmp|old)\.([0-9]{1,9})$') { continue }
        $kind = $Matches[1]
        $owner = [int]$Matches[2]
        if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { continue }
        if ($owner -ne $PID -and (Get-Process -Id $owner -ErrorAction SilentlyContinue)) { continue }
        if ($kind -eq 'old' -and -not (Test-OwnerRecord (Join-Path $item.FullName '.skills-manager-install'))) { continue }
        $item
    }
}

function Remove-PythonLeftovers([string]$Parent) {
    foreach ($item in @(Get-PythonLeftovers $Parent)) {
        Remove-Item -LiteralPath $item.FullName -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Restore-Python {
    # An interrupted replacement can leave only the set-aside copy: put it back.
    if (Get-PathItem $PythonDir) { return }
    foreach ($item in @(Get-PythonLeftovers (Split-Path -Parent $PythonDir))) {
        if ($item.Name -notlike '.python.sneck-old.*') { continue }
        try { [System.IO.Directory]::Move($item.FullName, $PythonDir); return } catch { }
    }
}

function Invoke-DownloadPython {
    if (-not $DryRun) {
        Restore-Python
        $current = Get-PathItem $PythonDir
        if ($current) {
            if ($current -isnot [System.IO.DirectoryInfo] -or
                ($current.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
                Fail "$PythonDir is not an ordinary directory; choose another location"
            }
            if (Test-PythonMarked) {
                $exe = Get-DownloadedPythonExe $PythonDir
                if (Test-PythonUsable $exe) {
                    Remove-PythonLeftovers (Split-Path -Parent $PythonDir)
                    return $exe
                }
            } else {
                Fail "$PythonDir exists and was not installed by this script; move it or choose another location"
            }
        }
    }
    $triple = Get-PythonTriple
    if (-not $triple -or -not $PythonHashes.ContainsKey($triple)) {
        Fail 'no Python 3.11 or newer found, and this operating system or CPU is unknown. Install Python 3.11 or newer from python.org, or install uv (https://docs.astral.sh/uv/) and run this again: uv fetches Python for you.'
    }
    $sha = $PythonHashes[$triple]
    $url = "$PythonBaseUrl-$triple-install_only_stripped.tar.gz"
    Say 'no Python 3.11 or newer found'
    Say "downloading Python $PythonVersion (about 20-32 MB) from $url"
    Say "into $PythonDir"
    if ($DryRun) {
        Say "dry run: would verify SHA-256 $sha and extract Python into $PythonDir"
        return (Get-DownloadedPythonExe $PythonDir)
    }
    if (-not (Have 'tar')) {
        Fail 'no Python 3.11 or newer found and tar is not available; nothing was downloaded.'
    }
    $parent = Split-Path -Parent $PythonDir
    if (-not (Test-Path -LiteralPath $parent -PathType Container)) {
        [void] [System.IO.Directory]::CreateDirectory($parent)
    }
    Remove-PythonLeftovers $parent
    $tmp = Join-Path $parent ('.python.sneck-tmp.' + $PID)
    [void] [System.IO.Directory]::CreateDirectory($tmp)
    $archive = Join-Path $tmp 'python.tar.gz'
    try {
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        } catch { }
        # The progress bar makes this many times slower in Windows PowerShell 5.1.
        $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive
    } catch {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        Fail-Step 'downloading Python' 1
    }
    $actual = ''
    try { $actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() } catch { $actual = '' }
    if ($actual -ne $sha) {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        Fail "checksum mismatch for Python $PythonVersion; expected $sha but got $actual. Nothing was installed."
    }
    $global:LASTEXITCODE = 0
    & tar -xzf $archive -C $tmp 2>$null
    $tarStatus = $LASTEXITCODE
    if ($tarStatus -ne 0) {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        Fail-Step 'extracting Python' $tarStatus
    }
    Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
    $extracted = Join-Path $tmp 'python'
    $extractedExe = Get-DownloadedPythonExe $extracted
    if (-not (Test-Path -LiteralPath $extracted -PathType Container) -or -not (Test-PythonUsable $extractedExe)) {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        Fail 'the downloaded Python archive did not contain a working interpreter; nothing was installed.'
    }
    [System.IO.File]::WriteAllText((Join-Path $extracted '.skills-manager-install'), $PythonOwner, [System.Text.Encoding]::ASCII)
    if (Test-Path -LiteralPath $PythonDir) {
        $old = Join-Path $parent ('.python.sneck-old.' + $PID)
        [System.IO.Directory]::Move($PythonDir, $old)
        try {
            [System.IO.Directory]::Move($extracted, $PythonDir)
        } catch {
            try { [System.IO.Directory]::Move($old, $PythonDir) } catch { }
            Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
            Fail "could not move the downloaded Python into $PythonDir"
        }
        try { [System.IO.Directory]::Delete($old, $true) } catch { }
    } else {
        try {
            [System.IO.Directory]::Move($extracted, $PythonDir)
        } catch {
            Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
            Fail "could not move the downloaded Python into $PythonDir"
        }
    }
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Say "using Python $PythonVersion from $PythonDir"
    return (Get-DownloadedPythonExe $PythonDir)
}

function Get-Exe([string]$Dir, [string]$Name) {
    $exe = Join-Path $Dir "$Name.exe"
    if (Test-Path -LiteralPath $exe -PathType Leaf) { return $exe }
    return (Join-Path $Dir $Name)
}

function Get-VenvBin([string]$Root) {
    if (Test-Path -LiteralPath (Join-Path $Root 'Scripts') -PathType Container) { return (Join-Path $Root 'Scripts') }
    return (Join-Path $Root 'bin')
}

function Test-RealLauncher([string]$Bin, [string]$Name) {
    foreach ($candidate in @((Join-Path $Bin "$Name.exe"), (Join-Path $Bin $Name))) {
        if (Test-PlainFile $candidate) { return $true }
    }
    return $false
}

function Get-PathItem([string]$Path) {
    Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
}

function Test-PlainFile([string]$Path) {
    $item = Get-PathItem $Path
    return ($item -is [System.IO.FileInfo] -and -not ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint))
}

function Test-PlainDirectory([string]$Path) {
    $item = Get-PathItem $Path
    return ($item -is [System.IO.DirectoryInfo] -and -not ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint))
}

function Test-ExactFile([string]$Path, [string]$Content) {
    if (-not (Test-PlainFile $Path)) { return $false }
    if ((Get-PathItem $Path).Length -ne $Content.Length) { return $false }
    try { return ([System.IO.File]::ReadAllText($Path) -ceq $Content) } catch { return $false }
}

function Test-ExactFileAny([string]$Path, [string[]]$Contents) {
    foreach ($candidate in $Contents) {
        if (Test-ExactFile $Path $candidate) { return $true }
    }
    return $false
}

function Write-ExactFile([string]$Path, [string]$Content) {
    Write-Host "+ write $Path"
    if ($DryRun) { return }
    $dir = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) {
        [void] [System.IO.Directory]::CreateDirectory($dir)
    }
    $bytes = [System.Text.Encoding]::ASCII.GetBytes($Content)
    $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
    try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
}

function Test-MarkedVenv {
    return ((Test-PlainFile $OwnerPath) -and (Get-PathItem $OwnerPath).Length -eq $VenvOwner.Length -and
            [System.IO.File]::ReadAllText($OwnerPath) -ceq $VenvOwner)
}

function Test-ProductMetadata([string]$Path) {
    if (-not (Test-PlainFile $Path) -or (Get-PathItem $Path).Length -gt 1048576) { return $false }
    $reader = [System.IO.File]::OpenText($Path)
    try {
        while (($line = $reader.ReadLine())) {
            if ($line -match '^Name: ') { return (($line -eq "Name: $NewDist") -or ($line -eq "Name: $OldDist")) }
        }
        return $false
    } finally {
        $reader.Dispose()
    }
}

function Test-LegacyVenv {
    # Previous releases kept no ownership record. Only their dedicated app
    # directory is eligible, with both the launcher and distribution metadata.
    if ($Prefix -ne $DefaultPrefix -or -not (Test-PlainFile $VenvConfig)) { return $false }
    $bin = Get-VenvBin $Prefix
    if (-not (Test-PlainDirectory $bin) -or -not (Test-PlainFile (Get-Exe $bin $Command))) { return $false }
    $lib = Join-Path $Prefix 'Lib'
    $site = Join-Path $lib 'site-packages'
    if (-not (Test-PlainDirectory $lib) -or -not (Test-PlainDirectory $site)) { return $false }
    $found = @(Get-ChildItem -LiteralPath $site -Directory -Filter '*.dist-info' -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like 'sneck-*' -or $_.Name -like 'skill_control_plane-*' })
    foreach ($metadata in $found) {
        if ($metadata.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { continue }
        if (Test-ProductMetadata (Join-Path $metadata.FullName 'METADATA')) { return $true }
    }
    return $false
}

function Write-VenvOwner {
    Say "recording virtual environment ownership in $OwnerPath"
    if ($DryRun) { return }
    $marker = [System.IO.File]::Open($OwnerPath, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($VenvOwner)
        $marker.Write($bytes, 0, $bytes.Length)
    } finally { $marker.Dispose() }
}

function Test-VenvHealthy {
    if (-not (Test-PlainFile $VenvConfig)) { return $false }
    $bin = Get-VenvBin $Prefix
    $py = Get-Exe $bin 'python'
    if (-not (Test-PlainFile $py)) { return $false }
    $ErrorActionPreference = 'Continue'
    try {
        & $py -c 'import pip' 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Clear-Venv {
    foreach ($item in (Get-ChildItem -LiteralPath $Prefix -Force -ErrorAction SilentlyContinue)) {
        if ($item.Name -eq '.skills-manager-install') { continue }
        Write-Host "+ remove $($item.FullName)"
        if ($DryRun) { continue }
        if ($item -is [System.IO.DirectoryInfo]) {
            if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                [System.IO.Directory]::Delete($item.FullName, $false)
            } else {
                [System.IO.Directory]::Delete($item.FullName, $true)
            }
        } else {
            [System.IO.File]::Delete($item.FullName)
        }
    }
}

function Open-VenvLock {
    if ($DryRun) { return $null }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $digest = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Prefix.ToUpperInvariant()))
    } finally { $sha.Dispose() }
    $mutex = [System.Threading.Mutex]::new($false, 'SkillsManager-Venv-' + [System.BitConverter]::ToString($digest))
    try {
        if ($mutex.WaitOne(0)) { return $mutex }
    } catch [System.Threading.AbandonedMutexException] {
        return $mutex
    } catch {
        $mutex.Dispose()
        throw
    }
    $mutex.Dispose()
    Fail "could not lock $Prefix; another installer is using this directory"
}

function Close-VenvLock($Mutex) {
    if ($Mutex) {
        try { $Mutex.ReleaseMutex() }
        finally { $Mutex.Dispose() }
    }
}

function Test-VenvHasDist([string]$Name) {
    $filter = $(if ($Name -eq $OldDist) { 'skill_control_plane-*.dist-info' } else { "$Name-*.dist-info" })
    $sites = @(Join-Path $Prefix 'Lib/site-packages')
    foreach ($lib in @(Get-ChildItem -LiteralPath (Join-Path $Prefix 'lib') -Directory -Filter 'python*' -ErrorAction SilentlyContinue)) {
        $sites += Join-Path $lib.FullName 'site-packages'
    }
    foreach ($site in $sites) {
        if (Get-ChildItem -LiteralPath $site -Directory -Filter $filter -ErrorAction SilentlyContinue) { return $true }
    }
    return $false
}

# Both package names ship the same commands. Keep only the one just installed.
# pip removes commands and files by name, so reinstall after removing the other
# one, and also when an earlier run stopped between those two steps.
function Update-OtherDist([string]$VenvPython, [string]$Launcher) {
    $reinstall = $false
    if ((Test-VenvHasDist $OtherDist) -and ($DryRun -or (Test-VenvHasDist $Dist))) {
        Say "replacing the earlier $OtherDist install"
        Invoke-Step $VenvPython @('-m', 'pip', 'uninstall', '-y', '--disable-pip-version-check', $OtherDist) "removing $OtherDist with pip"
        $reinstall = $true
    }
    if (-not $DryRun -and (Test-VenvHasDist $Dist) -and -not (Test-PlainFile $Launcher)) { $reinstall = $true }
    if ($reinstall) {
        Invoke-Step $VenvPython @('-m', 'pip', 'install', '--force-reinstall', '--no-deps', '--disable-pip-version-check', $Spec) "reinstalling $Spec with pip"
    }
}

function Test-SelfCheck([string]$Launcher) {
    if ($DryRun) { return $true }
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    $version = & $Launcher --version 2>&1
    if ($LASTEXITCODE -ne 0 -or -not $version) {
        Say "self-check failed: $Launcher --version failed"
        return $false
    }
    $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('sneck-check-' + [guid]::NewGuid().ToString('N'))
    [void] [System.IO.Directory]::CreateDirectory($tmp)
    try {
        if (Have 'chmod') {
            & chmod 700 $tmp 2>$null | Out-Null
        }
        $global:LASTEXITCODE = 0
        $out = & $Launcher --data-dir $tmp doctor 2>&1
        $status = $LASTEXITCODE
        $text = ($out | Out-String)
        if ($status -eq 0) { return $true }
        if ($status -eq 1 -and $text -match 'issues found:' -and $text -match 'missing or unusable') { return $true }
        Say "self-check failed: $Launcher --data-dir <temporary folder> doctor exited $status"
        return $false
    } finally {
        try { [System.IO.Directory]::Delete($tmp, $true) } catch { }
    }
}

function Get-BinLauncherContent([string]$Target) {
    return $AliasComment + "`r`n" + '@"' + $Target + '" %*' + "`r`n"
}

function Get-VenvBinDir {
    return (Join-Path $AppDir 'bin')
}

function Test-VenvBinConflicts {
    $binDir = Get-VenvBinDir
    $scriptsDir = Get-VenvBin $Prefix
    $skillsContent = Get-BinLauncherContent (Get-Exe $scriptsDir $Command)
    $sneckContent = Get-BinLauncherContent (Join-Path $scriptsDir 'sneck')
    foreach ($name in @('skills-mgr.cmd', 'skills-mgr.exe')) {
        $path = Join-Path $binDir $name
        if (Get-PathItem $path) {
            if (-not (Test-ExactFile $path $skillsContent)) {
                Fail "$path exists and is not Sneck's; remove it before installing"
            }
        }
    }
    foreach ($path in @((Join-Path $binDir 'sneck.cmd'), (Join-Path $binDir 'sneck.exe'))) {
        if (Get-PathItem $path) {
            if (-not (Test-ExactFile $path $sneckContent)) {
                $State.SneckAvailable = $false
                Say "warning: $path is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
            }
        }
    }
    $scriptsAlias = Join-Path $scriptsDir 'sneck.cmd'
    if ((Get-PathItem $scriptsAlias) -and -not (Test-RealLauncher $scriptsDir $Sneck)) {
        if (-not (Test-ExactFile $scriptsAlias $SneckAliasContent)) {
            $State.SneckAvailable = $false
            Say "warning: $scriptsAlias is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
        }
    }
}

function Install-VenvLaunchers {
    $binDir = Get-VenvBinDir
    $scriptsDir = Get-VenvBin $Prefix
    $skillsContent = Get-BinLauncherContent (Get-Exe $scriptsDir $Command)
    $sneckContent = Get-BinLauncherContent (Join-Path $scriptsDir 'sneck')
    $scriptsAlias = Join-Path $scriptsDir 'sneck.cmd'
    if (Test-RealLauncher $scriptsDir $Sneck) {
        if (Test-ExactFile $scriptsAlias $SneckAliasContent) {
            Write-Host "+ remove $scriptsAlias"
            if (-not $DryRun) { [System.IO.File]::Delete($scriptsAlias) }
        }
    } elseif (-not (Get-PathItem $scriptsAlias)) {
        Write-ExactFile $scriptsAlias $SneckAliasContent
    } elseif (-not (Test-ExactFile $scriptsAlias $SneckAliasContent)) {
        $State.SneckAvailable = $false
        Say "warning: $scriptsAlias is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
    }
    if ($State.SneckAvailable) {
        $binSneck = Join-Path $binDir 'sneck.cmd'
        if (-not (Get-PathItem $binSneck)) {
            Write-ExactFile $binSneck $sneckContent
        } elseif (-not (Test-ExactFile $binSneck $sneckContent)) {
            $State.SneckAvailable = $false
            Say "warning: $binSneck is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
        }
    }
    $binSkills = Join-Path $binDir 'skills-mgr.cmd'
    if (-not (Get-PathItem $binSkills)) {
        Write-ExactFile $binSkills $skillsContent
    } elseif (-not (Test-ExactFile $binSkills $skillsContent)) {
        Fail "$binSkills exists and is not Sneck's; remove it before installing"
    }
}

function Remove-OwnedVenv {
    $mutex = Open-VenvLock
    try {
        $removedAny = $false
        $binDir = Get-VenvBinDir
        $scriptsDir = Get-VenvBin $Prefix
        $skillsContents = @()
        $sneckContents = @()
        foreach ($candidateDir in @((Join-Path $Prefix 'Scripts'), (Join-Path $Prefix 'bin'))) {
            $skillsContents += Get-BinLauncherContent (Get-Exe $candidateDir $Command)
            $sneckContents += Get-BinLauncherContent (Join-Path $candidateDir 'sneck')
        }
        $current = Get-PathItem $Prefix
        if ($current) {
            if ($current -isnot [System.IO.DirectoryInfo] -or
                ($current.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -or
                (-not (Test-MarkedVenv) -and -not (Test-LegacyVenv))) {
                Say "leaving $Prefix alone: ownership could not be verified"
                foreach ($path in @((Join-Path $binDir 'sneck.cmd'), (Join-Path $binDir 'skills-mgr.cmd'))) {
                    $owned = if ($path.EndsWith('sneck.cmd')) { Test-ExactFileAny $path $sneckContents } else { Test-ExactFileAny $path $skillsContents }
                    if ($owned) {
                        Write-Host "+ remove $path"
                        if (-not $DryRun) { [System.IO.File]::Delete($path) }
                        $removedAny = $true
                    }
                }
                return $removedAny
            }
            $scriptsAlias = Join-Path $scriptsDir 'sneck.cmd'
            if (Test-ExactFile $scriptsAlias $SneckAliasContent) {
                Write-Host "+ remove $scriptsAlias"
                if (-not $DryRun) { [System.IO.File]::Delete($scriptsAlias) }
                $removedAny = $true
            }
            foreach ($path in @((Join-Path $binDir 'sneck.cmd'), (Join-Path $binDir 'skills-mgr.cmd'))) {
                $owned = if ($path.EndsWith('sneck.cmd')) { Test-ExactFileAny $path $sneckContents } else { Test-ExactFileAny $path $skillsContents }
                if ($owned) {
                    Write-Host "+ remove $path"
                    if (-not $DryRun) { [System.IO.File]::Delete($path) }
                    $removedAny = $true
                }
            }
            Write-Host "+ remove virtual environment $Prefix"
            # Directory.Delete treats the path literally and does not recurse
            # through reparse points on Windows, including in .NET Framework.
            if (-not $DryRun) { [System.IO.Directory]::Delete($Prefix, $true) }
            $removedAny = $true
        } else {
            foreach ($path in @((Join-Path $binDir 'sneck.cmd'), (Join-Path $binDir 'skills-mgr.cmd'))) {
                $owned = if ($path.EndsWith('sneck.cmd')) { Test-ExactFileAny $path $sneckContents } else { Test-ExactFileAny $path $skillsContents }
                if ($owned) {
                    Write-Host "+ remove $path"
                    if (-not $DryRun) { [System.IO.File]::Delete($path) }
                    $removedAny = $true
                }
            }
        }
        if ((Get-PathItem $PythonDir)) {
            if ((Test-PlainDirectory $PythonDir) -and (Test-PythonMarked)) {
                Write-Host "+ remove downloaded Python $PythonDir"
                if (-not $DryRun) { [System.IO.Directory]::Delete($PythonDir, $true) }
                $removedAny = $true
            } else {
                Say "leaving $PythonDir alone: ownership could not be verified"
            }
        }
        if (-not $DryRun) {
            # Only the installer's own folders, never one chosen with -Prefix.
            Remove-PythonLeftovers $AppDir
            foreach ($dir in @($BinDir, $AppDir)) {
                if ((Test-PlainDirectory $dir) -and -not (Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue)) {
                    try { [System.IO.Directory]::Delete($dir, $false) } catch { }
                }
            }
        }
        return $removedAny
    } finally { Close-VenvLock $mutex }
}

function Test-UvHoldsDist([string]$Name) {
    $ErrorActionPreference = 'Continue'
    $lines = & uv tool list 2>$null
    foreach ($line in $lines) {
        if ($line -match "^$([regex]::Escape($Name)) ") { return $true }
    }
    return $false
}

function Get-UvBinDir {
    $ErrorActionPreference = 'Continue'
    $lines = @(& uv tool dir --bin 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $lines) { return $null }
    return ([string]$lines[0]).Trim()
}

function Get-UvToolsDir {
    $ErrorActionPreference = 'Continue'
    $lines = @(& uv tool dir 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $lines) { return $null }
    return ([string]$lines[0]).Trim()
}

function Get-UvCommands([string]$Name) {
    $ErrorActionPreference = 'Continue'
    $inside = $false
    $found = @()
    foreach ($line in (& uv tool list 2>$null)) {
        $text = [string]$line
        if ($text -match "^$([regex]::Escape($Name)) ") { $inside = $true; continue }
        if ($text -match '^-\s*(.+)$') {
            if ($inside) { $found += $Matches[1].Trim() }
            continue
        }
        $inside = $false
    }
    return $found
}

function Test-UvConflict([string]$Bin, [string]$Tools) {
    $commands = @(Get-UvCommands $NewDist) + @(Get-UvCommands $OldDist)
    $holds = (Test-UvHoldsDist $NewDist) -or (Test-UvHoldsDist $OldDist)
    foreach ($name in @($Sneck, $Command, $LegacyCommand)) {
        $cmdPath = Join-Path $Bin "$name.cmd"
        if (Get-PathItem $cmdPath) {
            if ($name -ne $Sneck -or -not (Test-ExactFile $cmdPath $SneckAliasContent)) { return $cmdPath }
        }
        $exePath = Join-Path $Bin "$name.exe"
        if (Get-PathItem $exePath) {
            if (-not ($holds -and ($commands -contains $name))) { return $exePath }
        }
    }
    return $null
}

function Install-UvLaunchers([string]$Bin, [string]$Tools) {
    $commands = @(Get-UvCommands $Dist)
    $real = Join-Path $Tools "$Dist/Scripts/$Sneck.exe"
    $realAlt = Join-Path $Tools "$Dist/bin/$Sneck"
    $provides = ($commands -contains $Sneck) -or (Test-PlainFile $real) -or (Test-PlainFile $realAlt)
    $aliasPath = Join-Path $Bin "$Sneck.cmd"
    if ($provides) {
        if (Test-ExactFile $aliasPath $SneckAliasContent) {
            Write-Host "+ remove $aliasPath"
            if (-not $DryRun) { [System.IO.File]::Delete($aliasPath) }
        }
        $State.SneckAvailable = $true
    } else {
        if (-not (Get-PathItem $aliasPath)) {
            Write-ExactFile $aliasPath $SneckAliasContent
            $State.SneckAvailable = $true
        } elseif (Test-ExactFile $aliasPath $SneckAliasContent) {
            $State.SneckAvailable = $true
        } else {
            $State.SneckAvailable = $false
            Say "warning: $aliasPath is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
        }
    }
}

function Test-PipxHoldsDist([string]$Name) {
    $ErrorActionPreference = 'Continue'
    $lines = & pipx list --short 2>$null
    foreach ($line in $lines) {
        if ($line -match "^$([regex]::Escape($Name)) ") { return $true }
    }
    return $false
}

function Get-PipxValue([string]$Key) {
    $ErrorActionPreference = 'Continue'
    $lines = @(& pipx environment --value $Key 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $lines) { return $null }
    return ([string]$lines[0]).Trim()
}

function Test-PipxConflict([string]$Bin, [string]$Venvs) {
    $held = @(@($NewDist, $OldDist) | Where-Object { Test-PipxHoldsDist $_ })
    foreach ($name in @($Sneck, $Command, $LegacyCommand)) {
        $cmdPath = Join-Path $Bin "$name.cmd"
        if (Get-PathItem $cmdPath) {
            if ($name -ne $Sneck -or -not (Test-ExactFile $cmdPath $SneckAliasContent)) { return $cmdPath }
        }
        $exePath = Join-Path $Bin "$name.exe"
        if (Get-PathItem $exePath) {
            $inVenv = $false
            foreach ($package in $held) {
                $venvRoot = Join-Path $Venvs $package
                if ((Test-PlainFile (Join-Path $venvRoot "Scripts/$name.exe")) -or (Test-PlainFile (Join-Path $venvRoot "bin/$name"))) {
                    $inVenv = $true
                }
            }
            if (-not $inVenv) { return $exePath }
        }
    }
    return $null
}

function Install-PipxLaunchers([string]$Bin, [string]$Venvs) {
    $venvRoot = Join-Path $Venvs $Dist
    $provides = (Test-PlainFile (Join-Path $venvRoot "Scripts/$Sneck.exe")) -or (Test-PlainFile (Join-Path $venvRoot "bin/$Sneck"))
    $aliasPath = Join-Path $Bin "$Sneck.cmd"
    if ($provides) {
        if (Test-ExactFile $aliasPath $SneckAliasContent) {
            Write-Host "+ remove $aliasPath"
            if (-not $DryRun) { [System.IO.File]::Delete($aliasPath) }
        }
        $State.SneckAvailable = $true
    } else {
        if (-not (Get-PathItem $aliasPath)) {
            Write-ExactFile $aliasPath $SneckAliasContent
            $State.SneckAvailable = $true
        } elseif (Test-ExactFile $aliasPath $SneckAliasContent) {
            $State.SneckAvailable = $true
        } else {
            $State.SneckAvailable = $false
            Say "warning: $aliasPath is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
        }
    }
}

function Test-DirOnPath([string]$Dir) {
    $want = [System.IO.Path]::GetFullPath($Dir).TrimEnd([char[]] @('\', '/'))
    $sep = [string][System.IO.Path]::PathSeparator
    foreach ($entry in ($env:Path -split [regex]::Escape($sep))) {
        if (-not $entry) { continue }
        try {
            $full = [System.IO.Path]::GetFullPath($entry).TrimEnd([char[]] @('\', '/'))
        } catch { continue }
        if ($full -ieq $want) { return $true }
    }
    return $false
}

function Test-CommandOurs([string]$Name, [string]$Dir) {
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $cmd) { return $false }
    $source = $cmd.Source
    if (-not $source) { $source = $cmd.Path }
    if (-not $source) { return $false }
    try {
        $full = [System.IO.Path]::GetFullPath($source)
        $want = [System.IO.Path]::GetFullPath($Dir).TrimEnd([char[]] @('\', '/'))
        $parent = [System.IO.Path]::GetDirectoryName($full).TrimEnd([char[]] @('\', '/'))
    } catch { return $false }
    return ($parent -ieq $want)
}

function Get-CommandSource([string]$Name) {
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $cmd) { return $null }
    if ($cmd.Source) { return $cmd.Source }
    if ($cmd.Path) { return $cmd.Path }
    return $null
}

if ($Help) {
    @'
Install Sneck in one step. For releases that do not ship a `sneck` command
yet, the installer creates a `sneck` alias beside `skills-mgr`.

  -Method M       uv, pipx or venv (default: reuse an existing install, else the first available)
  -Version V      install this PyPI release instead of the latest
                  (1.0.2 and earlier install as skill-control-plane)
  -Source         install the current GitHub main branch instead of PyPI
  -From SPEC      install from any pip spec: a local checkout, a URL, a wheel
  -WithTiktoken   also install tiktoken for exact token counts
  -Prefix DIR     venv method: where the environment lives
  -DryRun         print the commands and the Python download step, change nothing
  -Uninstall      remove what this script installed (your skills stay)

The venv method downloads a private Python 3.13 (about 20-32 MB) when no
Python 3.11 or newer with venv and pip is available.
'@ | Write-Host
    return
}

if ($Method -and @('uv', 'pipx', 'venv') -notcontains $Method) {
    Fail "-Method must be uv, pipx or venv, got '$Method'"
}
$ExplicitMethod = [bool]$Method

$installBase = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { Join-Path $HOME '.local/share' }
# Not "sneck": on some systems that folder holds the manager's data.
$NewAppDir = Join-Path $installBase 'sneck-app'
$OldAppDir = Join-Path $installBase 'skill-control-plane'
$AppDir = $NewAppDir
if (-not (Test-Path -LiteralPath $NewAppDir) -and (Test-Path -LiteralPath $OldAppDir -PathType Container)) {
    $AppDir = $OldAppDir
}
$DefaultPrefix = [System.IO.Path]::GetFullPath((Join-Path $AppDir 'venv'))
$PythonDir = [System.IO.Path]::GetFullPath((Join-Path $AppDir 'python'))
$PythonOwnerPath = Join-Path $PythonDir '.skills-manager-install'
$BinDir = [System.IO.Path]::GetFullPath((Join-Path $AppDir 'bin'))
if (-not $Prefix) { $Prefix = $DefaultPrefix }
$Prefix = [System.IO.Path]::GetFullPath($Prefix)
if ($Prefix -eq [System.IO.Path]::GetPathRoot($Prefix)) { Fail '-Prefix needs a virtual environment directory' }
$Prefix = $Prefix.TrimEnd([char[]] @([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar))
$VenvConfig = Join-Path $Prefix 'pyvenv.cfg'
$OwnerPath = Join-Path $Prefix '.skills-manager-install'

$MethodBin = $null
# A table, not a script-scoped variable: with options this file runs as a script
# block, where functions cannot set the caller's variables.
$State = @{ SneckAvailable = $true }
$SneckDir = $null
$CommandDir = $null
$NextLauncher = $null
$installed = $null

$Spec = $Dist
if ($Source) { $Spec = $SourceArchive }
if ($From) { $Spec = $From }
if ($Version) {
    if ($Source -or $From) { Fail '-Version cannot be combined with -Source or -From' }
    if ($Version -notmatch '^[0-9A-Za-z][0-9A-Za-z.+!-]*$') { Fail "invalid -Version '$Version'" }
    if ($Version -match '^(0\.|1\.0($|\.))') { $Dist = $OldDist; $OtherDist = $NewDist }
    $Spec = "$Dist==$Version"
}
if ((($Spec -split '[\\/]')[-1]) -match '^skill[-_]control[-_]plane') { $Dist = $OldDist; $OtherDist = $NewDist }
if ($Spec.StartsWith('-')) { Fail "a package spec cannot start with '-'" }

if ($Uninstall) {
    $ErrorActionPreference = 'Continue'
    $removed = $false
    if ((-not $Method -or $Method -eq 'uv') -and (Have 'uv')) {
        foreach ($package in @($NewDist, $OldDist)) {
            if (Test-UvHoldsDist $package) { Invoke-Step 'uv' @('tool', 'uninstall', $package) 'uv tool uninstall'; $removed = $true }
        }
        $uvBin = Get-UvBinDir
        if ($uvBin) {
            $alias = Join-Path $uvBin "$Sneck.cmd"
            if (Test-ExactFile $alias $SneckAliasContent) {
                Write-Host "+ remove $alias"
                if (-not $DryRun) { [System.IO.File]::Delete($alias) }
                $removed = $true
            }
        }
    }
    if ((-not $Method -or $Method -eq 'pipx') -and (Have 'pipx')) {
        foreach ($package in @($NewDist, $OldDist)) {
            if (Test-PipxHoldsDist $package) { Invoke-Step 'pipx' @('uninstall', $package) 'pipx uninstall'; $removed = $true }
        }
        $pipxBin = Get-PipxValue 'PIPX_BIN_DIR'
        if ($pipxBin) {
            $alias = Join-Path $pipxBin "$Sneck.cmd"
            if (Test-ExactFile $alias $SneckAliasContent) {
                Write-Host "+ remove $alias"
                if (-not $DryRun) { [System.IO.File]::Delete($alias) }
                $removed = $true
            }
        }
    }
    if (-not $Method -or $Method -eq 'venv') {
        $ErrorActionPreference = 'Stop'
        if (Remove-OwnedVenv) { $removed = $true }
        # The other default folder, if an install of each name is present.
        $otherApp = $(if ($AppDir -eq $NewAppDir) { $OldAppDir } else { $NewAppDir })
        if ($Prefix -eq $DefaultPrefix -and (Test-Path -LiteralPath $otherApp)) {
            $AppDir = $otherApp
            $Prefix = [System.IO.Path]::GetFullPath((Join-Path $AppDir 'venv'))
            $DefaultPrefix = $Prefix
            $PythonDir = [System.IO.Path]::GetFullPath((Join-Path $AppDir 'python'))
            $PythonOwnerPath = Join-Path $PythonDir '.skills-manager-install'
            $BinDir = [System.IO.Path]::GetFullPath((Join-Path $AppDir 'bin'))
            $VenvConfig = Join-Path $Prefix 'pyvenv.cfg'
            $OwnerPath = Join-Path $Prefix '.skills-manager-install'
            if (Remove-OwnedVenv) { $removed = $true }
        }
    }
    if (-not $removed) { Say 'nothing installed by this script was found' }
    elseif ($DryRun) { Say 'dry run: nothing was changed' }
    else { Say "removed. Your skills and the manager's data directory were not touched." }
    return
}

if (-not $Method) {
    if ((Test-MarkedVenv) -or (Test-LegacyVenv)) { $Method = 'venv' }
    elseif ((Have 'uv') -and ((Test-UvHoldsDist $NewDist) -or (Test-UvHoldsDist $OldDist))) { $Method = 'uv' }
    elseif ((Have 'pipx') -and ((Test-PipxHoldsDist $NewDist) -or (Test-PipxHoldsDist $OldDist))) { $Method = 'pipx' }
    elseif (Have 'uv') { $Method = 'uv' }
    elseif (Have 'pipx') { $Method = 'pipx' }
    else { $Method = 'venv' }
}
if ($Method -eq 'uv') {
    if (-not (Have 'uv')) { Fail 'uv is not on PATH' }
    $MethodBin = Get-UvBinDir
    if (-not $MethodBin) { Fail "could not find uv's bin folder" }
    $UvTools = Get-UvToolsDir
    if (-not $UvTools) { $UvTools = '' }
    $conflict = Test-UvConflict $MethodBin $UvTools
    if ($conflict) {
        if ($ExplicitMethod) {
            Fail "$conflict is another program, not Sneck's; uv --force would overwrite it. Remove it or choose -Method venv."
        }
        Say "warning: $conflict is another program, not Sneck's; using the private virtual environment method so it is not replaced"
        $Method = 'venv'
        $MethodBin = $null
        $State.SneckAvailable = $true
    }
}
if ($Method -eq 'pipx') {
    if (-not (Have 'pipx')) { Fail 'pipx is not on PATH' }
    $MethodBin = Get-PipxValue 'PIPX_BIN_DIR'
    if (-not $MethodBin) { Fail "could not find pipx's bin folder" }
    $PipxVenvs = Get-PipxValue 'PIPX_LOCAL_VENVS'
    if (-not $PipxVenvs) { $PipxVenvs = '' }
    $conflict = Test-PipxConflict $MethodBin $PipxVenvs
    if ($conflict) {
        if ($ExplicitMethod) {
            Fail "$conflict is another program, not Sneck's; pipx --force would overwrite it. Remove it or choose -Method venv."
        }
        Say "warning: $conflict is another program, not Sneck's; using the private virtual environment method so it is not replaced"
        $Method = 'venv'
        $MethodBin = $null
        $State.SneckAvailable = $true
    }
}
Say "installing $Spec with $Method"

switch ($Method) {
    'uv' {
        $uvArgs = @('tool', 'install', '--force', '--python', '>=3.11')
        if ($WithTiktoken) { $uvArgs += @('--with', 'tiktoken') }
        $hadOther = Test-UvHoldsDist $OtherDist
        Invoke-Step 'uv' ($uvArgs + @($Spec)) 'uv tool install'
        if ($hadOther -and ($DryRun -or (Test-UvHoldsDist $Dist))) {
            Say "replacing the earlier $OtherDist install"
            Invoke-Step 'uv' @('tool', 'uninstall', $OtherDist) 'uv tool uninstall'
            # uv removes the earlier tool's commands by name, including the ones
            # this install just took over, so put them back.
            Invoke-Step 'uv' ($uvArgs + @($Spec)) 'uv tool install'
        }
        Install-UvLaunchers $MethodBin $UvTools
        $SneckDir = $MethodBin
        $CommandDir = $MethodBin
        $installed = Get-Exe $MethodBin $Command
        $NextLauncher = $installed
        if (-not $DryRun) {
            if (-not (Test-PlainFile $installed)) { Fail "the package did not install a $Command launcher" }
            if (-not (Test-SelfCheck $installed)) { Fail "self-check failed after installing $Spec with $Method" }
        }
    }
    'pipx' {
        $python = Find-Python
        $pipxArgs = @('install', '--force')
        if ($python) { $pipxArgs += @('--python', $python) }
        $hadOther = Test-PipxHoldsDist $OtherDist
        Invoke-Step 'pipx' ($pipxArgs + @($Spec)) 'pipx install'
        if ($hadOther -and ($DryRun -or (Test-PipxHoldsDist $Dist))) {
            Say "replacing the earlier $OtherDist install"
            Invoke-Step 'pipx' @('uninstall', $OtherDist) 'pipx uninstall'
            # pipx keeps links this install took over. Where it removes commands
            # by name (copied launchers), put them back.
            if (-not $DryRun -and -not (Test-Path -LiteralPath (Get-Exe $MethodBin $Command))) {
                Invoke-Step 'pipx' ($pipxArgs + @($Spec)) 'pipx install'
            }
        }
        if ($WithTiktoken) { Invoke-Step 'pipx' @('inject', $Dist, 'tiktoken') 'pipx inject' }
        Install-PipxLaunchers $MethodBin $PipxVenvs
        $SneckDir = $MethodBin
        $CommandDir = $MethodBin
        $installed = Get-Exe $MethodBin $Command
        $NextLauncher = $installed
        if (-not $DryRun) {
            if (-not (Test-PlainFile $installed)) { Fail "the package did not install a $Command launcher" }
            if (-not (Test-SelfCheck $installed)) { Fail "self-check failed after installing $Spec with $Method" }
        }
    }
    'venv' {
        foreach ($name in @('PYTHONHOME', 'PYTHONPATH', 'PIP_TARGET', 'PIP_PREFIX', 'PIP_ROOT')) {
            Remove-Item -Path "Env:$name" -ErrorAction SilentlyContinue
        }
        $env:PIP_USER = '0'
        $env:PIP_NO_INPUT = '1'
        Test-VenvBinConflicts
        $python = Find-Python
        if (-not $python) { $python = Invoke-DownloadPython }
        if (-not $python) { Fail 'no Python 3.11 or newer found. Install one from python.org, or install uv (https://docs.astral.sh/uv/) and run this again: uv fetches Python for you.' }
        Say "using $python"
        $mutex = Open-VenvLock
        try {
            $current = Get-PathItem $Prefix
            if ($current) {
                if ($current -isnot [System.IO.DirectoryInfo] -or ($current.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
                    Fail "$Prefix is not an ordinary directory; choose another -Prefix"
                }
                if (-not (Test-MarkedVenv)) {
                    if (-not (Test-LegacyVenv)) { Fail "$Prefix does not belong to Sneck; choose another -Prefix" }
                    Write-VenvOwner
                }
                if (-not $DryRun -and -not (Test-VenvHealthy)) {
                    Say "rebuilding the virtual environment in $Prefix"
                    Clear-Venv
                    Invoke-Step $python @('-m', 'venv', $Prefix) 'creating the virtual environment'
                }
            } else {
                if (-not $DryRun) { [void] [System.IO.Directory]::CreateDirectory($Prefix) }
                Write-VenvOwner
            }
            if (-not (Test-PlainFile $VenvConfig)) {
                if (Get-PathItem $VenvConfig) { Fail "$VenvConfig is not a regular file" }
                Invoke-Step $python @('-m', 'venv', $Prefix) 'creating the virtual environment'
            }
            $bin = Get-VenvBin $Prefix
            if (-not $DryRun -and -not (Test-PlainDirectory $bin)) { Fail "$bin is not an ordinary directory" }
            $venvPython = Get-Exe $bin 'python'
            $pipArgs = @('-m', 'pip', 'install', '--upgrade', '--disable-pip-version-check', $Spec)
            if ($WithTiktoken) { $pipArgs += 'tiktoken' }
            Invoke-Step $venvPython $pipArgs "installing $Spec with pip"
            $installed = Get-Exe $bin $Command
            Update-OtherDist $venvPython $installed
            if (-not $DryRun) {
                if (-not (Test-PlainFile $installed)) { Fail "the package did not install a $Command launcher" }
                Install-VenvLaunchers
                if (-not (Test-SelfCheck $installed)) {
                    Say 'self-check failed; reinstalling once with --force-reinstall'
                    Invoke-Step $venvPython ($pipArgs + @('--force-reinstall')) "reinstalling $Spec with pip"
                    Install-VenvLaunchers
                    if (-not (Test-SelfCheck $installed)) { Fail "self-check failed after reinstalling $Spec with $Method" }
                }
                $installedVersion = & $installed --version
                if ($LASTEXITCODE -ne 0) { Fail "$installed failed its version check" }
                Say "installed: $installedVersion"
            }
            $SneckDir = Get-VenvBinDir
            $CommandDir = $SneckDir
            $NextLauncher = Join-Path $SneckDir $(if ($State.SneckAvailable) { 'sneck.cmd' } else { 'skills-mgr.cmd' })
        } finally { Close-VenvLock $mutex }
    }
}

if ($DryRun) { Say 'dry run: nothing was changed'; return }

if (-not $installed) {
    $cmd = Get-Command $Command -ErrorAction SilentlyContinue
    if ($cmd) { $installed = $cmd.Source }
}
if ($installed -and $Method -ne 'venv') {
    Say ('installed: ' + (& $installed --version))
}
$foundSneck = Get-CommandSource $Sneck
if ($foundSneck) {
    if (-not $State.SneckAvailable -or -not (Test-CommandOurs $Sneck $SneckDir)) {
        Say "warning: sneck on your PATH is $foundSneck, another program; the terminal will run $foundSneck"
    }
}
if (-not (Test-DirOnPath $CommandDir)) {
    if ($Method -eq 'venv') {
        Say 'to run sneck by name in this terminal, run the line below. To keep it, add the line to your PowerShell profile:'
    } else {
        Say 'to run sneck by name in new terminals, run:'
    }
    if ($Method -eq 'uv') {
        Write-Host 'uv tool update-shell'
    } elseif ($Method -eq 'pipx') {
        Write-Host 'pipx ensurepath'
    } else {
        $sep = [string][System.IO.Path]::PathSeparator
        Write-Host ('$env:Path = "' + (Escape-PsDouble $CommandDir) + $sep + '$env:Path"')
    }
}
$next = $null
if ($State.SneckAvailable -and (Test-CommandOurs $Sneck $SneckDir)) {
    $next = 'sneck webui'
} elseif (Test-CommandOurs $Command $CommandDir) {
    $next = 'skills-mgr webui'
} else {
    $next = '& "' + $NextLauncher + '" webui'
}
Say "next step: run $next to open the local web app"
