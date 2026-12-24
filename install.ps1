# One-command installer for Sneck, Windows. PyPI package: sneck.
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/udayvarmora07/sneck/main/install.ps1 | iex"
#
# With options:
#
#   & ([scriptblock]::Create((irm https://raw.githubusercontent.com/udayvarmora07/sneck/main/install.ps1))) -WithTiktoken
#
# Order of preference: an existing installation (our virtual environment, then
# uv, then pipx), otherwise `uv tool install`, then `pipx install`, then a
# private virtual environment under %LOCALAPPDATA%\sneck-app\venv using a Python
# >= 3.11. When no suitable Python is found it downloads a private CPython
# (about 20-32 MB, SHA-256 checked) into %LOCALAPPDATA%\sneck-app\python. An
# install made by an earlier release is replaced, never left beside the new one.
#
# It never edits your PATH or profile, downloads another installer (it may
# download Python itself), or touches your skills or the manager's data
# directory. Uninstall leaves that data alone.

[CmdletBinding()]
param(
    [string]$Method = $env:SNECK_INSTALL_METHOD,
    [string]$Version = '',
    [switch]$Source,
    [string]$From = '',
    [switch]$WithTiktoken,
    [string]$Prefix = $env:SNECK_INSTALL_PREFIX,
    [switch]$DryRun,
    [switch]$Uninstall,
    [switch]$Help
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3

$AliasComment = '@rem Created by the Sneck installer.'

# --- Names used by earlier releases --------------------------------------
# Upgrade and uninstall need them to find and remove those installs. No other
# part of this script spells them out.
$OldDist = 'skill-control-plane'          # package and app folder
$OldDistInfo = 'skill_control_plane'      # its metadata folder
$OldCommand = 'skills-mgr'                # commands that are no longer installed
$OlderCommand = 'jackfield'
$OldRecordName = '.skills-manager-install' # ownership record file
$OldVenvOwner = "skill-control-plane venv 1`n"
$OldPythonOwner = "skill-control-plane python 1`n"
$OldMutexName = 'SkillsManager-Venv-'
# The `sneck.cmd` an earlier installer wrote beside the old command.
$OldAliasContent = $AliasComment + "`r`n" + '@"%~dp0skills-mgr.exe" %*' + "`r`n"
# -------------------------------------------------------------------------

$Dist = 'sneck'
$Sneck = 'sneck'
$SourceArchive = 'https://github.com/udayvarmora07/sneck/archive/refs/heads/main.tar.gz'
# Set to $true once PyPI has our sneck. Before that anyone could register the name,
# so this script installs from GitHub and never asks PyPI for it.
$OnPyPI = $false
# Ownership records written into the folders this script creates.
$RecordName = '.sneck-install'
$VenvOwner = "sneck venv 1`n"
$PythonOwner = "sneck python 1`n"
$PythonVersion = '3.13.18'
$PythonRelease = '20261215'
$PythonBaseUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/$PythonRelease/cpython-$PythonVersion%2B$PythonRelease"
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
    $dir = $null
    if ($Method -eq 'venv') { $dir = Get-VenvBin $Prefix }
    elseif ($Method -eq 'uv' -or $Method -eq 'pipx') { $dir = $MethodBin }
    if (-not $dir) { return $false }
    $ErrorActionPreference = 'Continue'
    foreach ($name in @($Sneck, $OldCommand)) {
        $candidate = Get-Exe $dir $name
        if (-not (Test-PlainFile $candidate)) { continue }
        & $candidate --version 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { return $true }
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

# Is $Dir ours, by the record written now or by the one earlier releases wrote?
function Test-Record([string]$Dir, [string]$Content, [string]$OldContent) {
    return ((Test-ExactFile (Join-Path $Dir $RecordName) $Content) -or
            (Test-ExactFile (Join-Path $Dir $OldRecordName) $OldContent))
}

function Test-PythonMarked([string]$Dir) { return (Test-Record $Dir $PythonOwner $OldPythonOwner) }

function Write-Record([string]$Dir, [string]$Content) {
    $path = Join-Path $Dir $RecordName
    if (Get-PathItem $path) { return }
    $stream = [System.IO.File]::Open($path, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
    try {
        $bytes = [System.Text.Encoding]::ASCII.GetBytes($Content)
        $stream.Write($bytes, 0, $bytes.Length)
    } finally { $stream.Dispose() }
}

# Once an install works, its folder carries only the current record.
function Rename-Record([string]$Dir, [string]$Content, [string]$OldContent) {
    $old = Join-Path $Dir $OldRecordName
    if ($DryRun -or -not (Test-PlainDirectory $Dir) -or -not (Test-ExactFile $old $OldContent)) { return }
    Write-Record $Dir $Content
    [System.IO.File]::Delete($old)
}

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
        if ($kind -eq 'old' -and -not (Test-PythonMarked $item.FullName)) { continue }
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
            if (Test-PythonMarked $PythonDir) {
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
    [System.IO.File]::WriteAllText((Join-Path $extracted $RecordName), $PythonOwner, [System.Text.Encoding]::ASCII)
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

function Test-MarkedVenv([string]$Root) {
    return (Test-Record $Root $VenvOwner $OldVenvOwner)
}

function Test-ProductMetadata([string]$Path) {
    if (-not (Test-PlainFile $Path) -or (Get-PathItem $Path).Length -gt 1048576) { return $false }
    $reader = [System.IO.File]::OpenText($Path)
    try {
        while (($line = $reader.ReadLine())) {
            if ($line -match '^Name: ') { return (($line -eq "Name: $Dist") -or ($line -eq "Name: $OldDist")) }
        }
        return $false
    } finally {
        $reader.Dispose()
    }
}

function Test-LegacyVenv([string]$Root) {
    # Early releases kept no ownership record. Only their dedicated app
    # directory is eligible, with both the launcher and distribution metadata.
    if (($Root -ne $DefaultPrefix -and $Root -ne $OldPrefix) -or
        -not (Test-PlainFile (Join-Path $Root 'pyvenv.cfg'))) { return $false }
    $bin = Get-VenvBin $Root
    if (-not (Test-PlainDirectory $bin) -or -not (Test-PlainFile (Get-Exe $bin $OldCommand))) { return $false }
    $lib = Join-Path $Root 'Lib'
    $site = Join-Path $lib 'site-packages'
    if (-not (Test-PlainDirectory $lib) -or -not (Test-PlainDirectory $site)) { return $false }
    $found = @(Get-ChildItem -LiteralPath $site -Directory -Filter '*.dist-info' -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like "$Dist-*" -or $_.Name -like "$OldDistInfo-*" })
    foreach ($metadata in $found) {
        if ($metadata.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { continue }
        if (Test-ProductMetadata (Join-Path $metadata.FullName 'METADATA')) { return $true }
    }
    return $false
}

function Test-OwnedVenv([string]$Root) {
    return ((Test-PlainDirectory $Root) -and ((Test-MarkedVenv $Root) -or (Test-LegacyVenv $Root)))
}

function Write-VenvOwner {
    Say "recording virtual environment ownership in $(Join-Path $Prefix $RecordName)"
    if ($DryRun) { return }
    Write-Record $Prefix $VenvOwner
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

# Empties an environment but keeps its ownership records, so an interrupted run
# can still tell that the folder is ours.
function Clear-Venv([string]$Root) {
    # Links go first: one whose target is already gone cannot be deleted.
    $items = @(Get-ChildItem -LiteralPath $Root -Force -ErrorAction SilentlyContinue |
        Sort-Object { -not ($_.Attributes -band [System.IO.FileAttributes]::ReparsePoint) })
    foreach ($item in $items) {
        if ($item.Name -eq $RecordName -or $item.Name -eq $OldRecordName) { continue }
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

function Enter-Mutex([string]$Name, [string]$Root) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $digest = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Root.ToUpperInvariant()))
    } finally { $sha.Dispose() }
    $mutex = [System.Threading.Mutex]::new($false, $Name + [System.BitConverter]::ToString($digest))
    try {
        if ($mutex.WaitOne(0)) { return $mutex }
    } catch [System.Threading.AbandonedMutexException] {
        return $mutex
    } catch {
        $mutex.Dispose()
        throw
    }
    $mutex.Dispose()
    Fail "could not lock $Root; another installer is using this directory"
}

function Close-VenvLock($Mutexes) {
    foreach ($mutex in @($Mutexes)) {
        if (-not $mutex) { continue }
        try { $mutex.ReleaseMutex() }
        finally { $mutex.Dispose() }
    }
}

# The second lock keeps an earlier installer out of the same environment.
function Open-VenvLock([string]$Root) {
    if ($DryRun) { return $null }
    $first = Enter-Mutex 'Sneck-Venv-' $Root
    try {
        $second = Enter-Mutex $OldMutexName $Root
    } catch {
        Close-VenvLock @($first)
        throw
    }
    return @($first, $second)
}

function Test-VenvHasDist([string]$Name, [string]$Root) {
    $sites = @(Join-Path $Root 'Lib/site-packages')
    foreach ($lib in @(Get-ChildItem -LiteralPath (Join-Path $Root 'lib') -Directory -Filter 'python*' -ErrorAction SilentlyContinue)) {
        $sites += Join-Path $lib.FullName 'site-packages'
    }
    foreach ($site in $sites) {
        if (Get-ChildItem -LiteralPath $site -Directory -Filter "$Name-*.dist-info" -ErrorAction SilentlyContinue) { return $true }
    }
    return $false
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

# Keep one package in the environment. pip removes files by name, so check the
# new command again afterwards.
function Update-OldDist([string]$VenvPython, [string]$Launcher) {
    if (-not (Test-VenvHasDist $OldDistInfo $Prefix)) { return }
    if (-not $DryRun -and -not (Test-VenvHasDist $Dist $Prefix)) { return }
    Say 'replacing the earlier install'
    Invoke-Step $VenvPython @('-m', 'pip', 'uninstall', '-y', '--disable-pip-version-check', $OldDist) 'removing the earlier package with pip'
    if (-not $DryRun -and -not (Test-VenvLauncher $Launcher)) {
        Invoke-Step $VenvPython @('-m', 'pip', 'install', '--force-reinstall', '--no-deps', '--disable-pip-version-check', $Spec) "reinstalling $Spec with pip"
        if (-not (Test-VenvLauncher $Launcher)) { Fail "self-check failed after reinstalling $Spec with $Method" }
    }
}

function Test-VenvLauncher([string]$Launcher) {
    if ($DryRun) { return $true }
    return ((Test-PlainFile $Launcher) -and (Test-SelfCheck $Launcher))
}

function Get-BinLauncherContent([string]$Target) {
    return $AliasComment + "`r`n" + '@"' + $Target + '" %*' + "`r`n"
}

# Removes $Path when it holds exactly one of the given contents.
function Remove-ExactFile([string]$Path, [string[]]$Contents) {
    foreach ($content in $Contents) {
        if (Test-ExactFile $Path $content) {
            Write-Host "+ remove $Path"
            if (-not $DryRun) { [System.IO.File]::Delete($Path) }
            return $true
        }
    }
    return $false
}

# Removes the launchers in <app>\bin that start a command inside $Root.
function Remove-VenvLaunchers([string]$App, [string]$Root, [string[]]$Names) {
    $binDir = Join-Path $App 'bin'
    $removedAny = $false
    foreach ($name in $Names) {
        $contents = @()
        foreach ($scripts in @((Join-Path $Root 'Scripts'), (Join-Path $Root 'bin'))) {
            $contents += Get-BinLauncherContent (Join-Path $scripts $name)
            $contents += Get-BinLauncherContent (Join-Path $scripts "$name.exe")
        }
        if (Remove-ExactFile (Join-Path $binDir "$name.cmd") $contents) { $removedAny = $true }
    }
    return $removedAny
}

function Test-VenvBinConflicts {
    $content = Get-BinLauncherContent (Join-Path (Get-VenvBin $Prefix) $Sneck)
    $binDir = Join-Path $AppDir 'bin'
    foreach ($path in @((Join-Path $binDir 'sneck.cmd'), (Join-Path $binDir 'sneck.exe'))) {
        if ((Get-PathItem $path) -and -not (Test-ExactFile $path $content)) {
            Fail "$path exists and is not Sneck's; remove it before installing"
        }
    }
}

function Install-VenvLauncher {
    $content = Get-BinLauncherContent (Join-Path (Get-VenvBin $Prefix) $Sneck)
    $path = Join-Path (Join-Path $AppDir 'bin') 'sneck.cmd'
    if (-not (Get-PathItem $path)) {
        Write-ExactFile $path $content
    } elseif (-not (Test-ExactFile $path $content)) {
        Fail "$path exists and is not Sneck's; remove it before installing"
    }
}

function Remove-OwnedPython([string]$Dir) {
    if (-not (Get-PathItem $Dir)) { return $false }
    if ((Test-PlainDirectory $Dir) -and (Test-PythonMarked $Dir)) {
        Write-Host "+ remove downloaded Python $Dir"
        if (-not $DryRun) { [System.IO.Directory]::Delete($Dir, $true) }
        return $true
    }
    Say "leaving $Dir alone: ownership could not be verified"
    return $false
}

# Only the installer's own folders, never one chosen with -Prefix.
function Remove-EmptyAppDirs([string]$App) {
    if ($DryRun) { return }
    Remove-PythonLeftovers $App
    foreach ($dir in @((Join-Path $App 'bin'), $App)) {
        if ((Test-PlainDirectory $dir) -and -not (Get-ChildItem -LiteralPath $dir -Force -ErrorAction SilentlyContinue)) {
            try { [System.IO.Directory]::Delete($dir, $false) } catch { }
        }
    }
}

# Uninstalls the environment $Root and what belongs to it in the app folder $App.
function Remove-OwnedVenv([string]$Root, [string]$App) {
    $mutex = Open-VenvLock $Root
    try {
        $removedAny = $false
        $names = @($Sneck, $OldCommand)
        $current = Get-PathItem $Root
        if ($current -and -not (Test-OwnedVenv $Root)) {
            Say "leaving $Root alone: ownership could not be verified"
            if (Remove-VenvLaunchers $App $Root $names) { $removedAny = $true }
            return $removedAny
        }
        if ($current) {
            foreach ($scripts in @((Join-Path $Root 'Scripts'), (Join-Path $Root 'bin'))) {
                if (Remove-ExactFile (Join-Path $scripts 'sneck.cmd') @($OldAliasContent)) { $removedAny = $true }
            }
        }
        if (Remove-VenvLaunchers $App $Root $names) { $removedAny = $true }
        if ($current) {
            Write-Host "+ remove virtual environment $Root"
            # Directory.Delete treats the path literally and does not recurse
            # through reparse points on Windows, including in .NET Framework.
            if (-not $DryRun) { [System.IO.Directory]::Delete($Root, $true) }
            $removedAny = $true
        }
        if (Remove-OwnedPython (Join-Path $App 'python')) { $removedAny = $true }
        Remove-EmptyAppDirs $App
        return $removedAny
    } finally { Close-VenvLock $mutex }
}

function Test-LinkedItem([string]$Path) {
    $item = Get-PathItem $Path
    return [bool]($item -and ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint))
}

# The new install works: remove what an earlier release left in its own app
# folder. Nothing without an ownership record (or its launcher) is removed, and
# a failure here only warns.
function Remove-OldApp {
    if ($Prefix -ne $DefaultPrefix -or -not (Test-Path -LiteralPath $OldAppDir)) { return }
    # A linked app folder may be the new one under another name.
    if ((Test-LinkedItem $OldAppDir) -or (Test-LinkedItem $AppDir)) { return }
    $oldBin = Join-Path $OldAppDir 'bin'
    $binWasOnPath = (Test-Path -LiteralPath $oldBin) -and (Test-DirOnPath $oldBin)
    try {
        if (Get-PathItem $OldPrefix) {
            if (-not (Test-OwnedVenv $OldPrefix)) { return }
            Say "removing the earlier install in $OldPrefix"
            if (-not $DryRun) { Write-Record $OldPrefix $VenvOwner }
            foreach ($scripts in @((Join-Path $OldPrefix 'Scripts'), (Join-Path $OldPrefix 'bin'))) {
                [void] (Remove-ExactFile (Join-Path $scripts 'sneck.cmd') @($OldAliasContent))
            }
            [void] (Remove-VenvLaunchers $OldAppDir $OldPrefix @($Sneck, $OldCommand))
            Clear-Venv $OldPrefix
            if (-not $DryRun) { [System.IO.Directory]::Delete($OldPrefix, $true) }
        } else {
            [void] (Remove-VenvLaunchers $OldAppDir $OldPrefix @($Sneck, $OldCommand))
        }
        $oldPython = Join-Path $OldAppDir 'python'
        if ((Test-PlainDirectory $oldPython) -and (Test-PythonMarked $oldPython)) {
            # An environment built from that Python still needs it.
            $needed = (Test-PlainFile $VenvConfig) -and
                ([System.IO.File]::ReadAllText($VenvConfig).IndexOf($OldAppDir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0)
            if (-not $needed) { [void] (Remove-OwnedPython $oldPython) }
        }
        Remove-EmptyAppDirs $OldAppDir
    } catch {
        Say "warning: could not remove all of the earlier install in $OldAppDir; remove it by hand. $($_.Exception.Message)"
    }
    if ($binWasOnPath -and -not $DryRun -and -not (Test-Path -LiteralPath $oldBin)) {
        Say "$oldBin is gone; remove it from your PATH"
    }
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

# The first program that installing would overwrite or remove. The old commands
# are only at risk when one of the two packages is already installed.
function Test-UvConflict([string]$Bin) {
    $held = (Test-UvHoldsDist $Dist) -or (Test-UvHoldsDist $OldDist)
    $commands = @(Get-UvCommands $Dist) + @(Get-UvCommands $OldDist)
    $names = @($Sneck)
    if ($held) { $names += @($OldCommand, $OlderCommand) }
    foreach ($name in $names) {
        $cmdPath = Join-Path $Bin "$name.cmd"
        if (Get-PathItem $cmdPath) {
            if ($name -ne $Sneck -or -not (Test-ExactFile $cmdPath $OldAliasContent)) { return $cmdPath }
        }
        $exePath = Join-Path $Bin "$name.exe"
        if (Get-PathItem $exePath) {
            if (-not ($held -and ($commands -contains $name))) { return $exePath }
        }
    }
    return $null
}

# Old command names that uv installed for us, noted before anything changes.
function Get-UvOldCommands {
    $commands = @(Get-UvCommands $Dist) + @(Get-UvCommands $OldDist)
    return @(@($OldCommand, $OlderCommand) | Where-Object { $commands -contains $_ })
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

function Test-PipxProvides([string]$Venvs, [string]$Name) {
    foreach ($package in @($Dist, $OldDist)) {
        if (-not (Test-PipxHoldsDist $package)) { continue }
        $venvRoot = Join-Path $Venvs $package
        if ((Test-PlainFile (Join-Path $venvRoot "Scripts/$Name.exe")) -or (Test-PlainFile (Join-Path $venvRoot "bin/$Name"))) {
            return $true
        }
    }
    return $false
}

function Test-PipxConflict([string]$Bin, [string]$Venvs) {
    $names = @($Sneck)
    if ((Test-PipxHoldsDist $Dist) -or (Test-PipxHoldsDist $OldDist)) { $names += @($OldCommand, $OlderCommand) }
    foreach ($name in $names) {
        $cmdPath = Join-Path $Bin "$name.cmd"
        if (Get-PathItem $cmdPath) {
            if ($name -ne $Sneck -or -not (Test-ExactFile $cmdPath $OldAliasContent)) { return $cmdPath }
        }
        $exePath = Join-Path $Bin "$name.exe"
        if ((Get-PathItem $exePath) -and -not (Test-PipxProvides $Venvs $name)) { return $exePath }
    }
    return $null
}

# After a good install: drop the old alias and the old command copies of ours.
function Remove-OldToolCommands([string]$Bin, [string[]]$Names) {
    [void] (Remove-ExactFile (Join-Path $Bin 'sneck.cmd') @($OldAliasContent))
    foreach ($name in $Names) {
        $path = Get-Exe $Bin $name
        if (-not (Test-PlainFile $path)) { continue }
        Write-Host "+ remove $path"
        if (-not $DryRun) { [System.IO.File]::Delete($path) }
    }
}

function Test-ToolLauncher([string]$Launcher) {
    if ($DryRun) { return }
    if (-not (Test-PlainFile $Launcher)) { Fail "the package did not install a $Sneck command" }
    if (-not (Test-SelfCheck $Launcher)) { Fail "self-check failed after installing $Spec with $Method" }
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
Install Sneck in one step.

  -Method M       uv, pipx or venv (default: reuse an existing install, else the first available)
  -Version V      install this PyPI release (1.1.0 or later); refused until
                  sneck is on PyPI
  -Source         install the current GitHub main branch (the default until
                  sneck is on PyPI)
  -From SPEC      install from any pip spec: a local checkout, a URL, a wheel
  -WithTiktoken   also install tiktoken for exact token counts
  -Prefix DIR     venv method: where the environment lives
  -DryRun         print the commands and the Python download step, change nothing
  -Uninstall      remove what this script installed (your skills stay)

The venv method downloads a private Python 3.13 (about 20-32 MB) when no
Python 3.11 or newer with venv and pip is available.

Environment: SNECK_INSTALL_METHOD and SNECK_INSTALL_PREFIX set the same
defaults as -Method and -Prefix.
'@ | Write-Host
    return
}

if ($Method -and @('uv', 'pipx', 'venv') -notcontains $Method) {
    Fail "-Method must be uv, pipx or venv, got '$Method'"
}
$ExplicitMethod = [bool]$Method

$installBase = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { Join-Path $HOME '.local/share' }
# Not "sneck": on some systems that folder holds the manager's data.
$AppDir = [System.IO.Path]::GetFullPath((Join-Path $installBase 'sneck-app'))
$OldAppDir = [System.IO.Path]::GetFullPath((Join-Path $installBase $OldDist))
$DefaultPrefix = [System.IO.Path]::GetFullPath((Join-Path $AppDir 'venv'))
$OldPrefix = [System.IO.Path]::GetFullPath((Join-Path $OldAppDir 'venv'))
$PythonDir = [System.IO.Path]::GetFullPath((Join-Path $AppDir 'python'))
if (-not $Prefix) { $Prefix = $DefaultPrefix }
$Prefix = [System.IO.Path]::GetFullPath($Prefix)
if ($Prefix -eq [System.IO.Path]::GetPathRoot($Prefix)) { Fail '-Prefix needs a virtual environment directory' }
$Prefix = $Prefix.TrimEnd([char[]] @([System.IO.Path]::DirectorySeparatorChar, [System.IO.Path]::AltDirectorySeparatorChar))
$VenvConfig = Join-Path $Prefix 'pyvenv.cfg'

$MethodBin = $null
$CommandDir = $null
$installed = $null

$Spec = if ($OnPyPI) { $Dist } else { $SourceArchive }
if ($Source) { $Spec = $SourceArchive }
if ($From) { $Spec = $From }
if ($Version) {
    if ($Source -or $From) { Fail '-Version cannot be combined with -Source or -From' }
    if ($Version -notmatch '^[0-9A-Za-z][0-9A-Za-z.+!-]*$') { Fail "invalid -Version '$Version'" }
    if ($Version -match '^(0($|[^0-9])|1$|1\.0($|[^0-9]))') { Fail 'versions before 1.1.0 cannot be installed with this script' }
    if (-not $OnPyPI) { Fail 'sneck is not on PyPI yet, so -Version has nothing to install; leave it out to install from GitHub' }
    $Spec = "$Dist==$Version"
}
# A folder says its own package name; anything else is judged by its name.
if (-not (Test-Path -LiteralPath $Spec -PathType Container)) {
    $oldPattern = '^(' + [regex]::Escape($OldDist) + '|' + [regex]::Escape($OldDistInfo) + ')'
    if ($Spec -match $oldPattern -or ($Spec -split '[\\/]')[-1] -match $oldPattern) {
        Fail 'versions before 1.1.0 cannot be installed with this script'
    }
}
if ($Spec.StartsWith('-')) { Fail "a package spec cannot start with '-'" }

if ($Uninstall) {
    $ErrorActionPreference = 'Continue'
    $removed = $false
    if ((-not $Method -or $Method -eq 'uv') -and (Have 'uv')) {
        $names = @(Get-UvOldCommands)
        foreach ($package in @($Dist, $OldDist)) {
            if (Test-UvHoldsDist $package) { Invoke-Step 'uv' @('tool', 'uninstall', $package) 'uv tool uninstall'; $removed = $true }
        }
        $uvBin = Get-UvBinDir
        if ($uvBin) {
            if (Remove-ExactFile (Join-Path $uvBin 'sneck.cmd') @($OldAliasContent)) { $removed = $true }
            # uv removes its own commands; this catches copies left behind.
            if ($removed -and -not $DryRun) { Remove-OldToolCommands $uvBin $names }
        }
    }
    if ((-not $Method -or $Method -eq 'pipx') -and (Have 'pipx')) {
        foreach ($package in @($Dist, $OldDist)) {
            if (Test-PipxHoldsDist $package) { Invoke-Step 'pipx' @('uninstall', $package) 'pipx uninstall'; $removed = $true }
        }
        $pipxBin = Get-PipxValue 'PIPX_BIN_DIR'
        if ($pipxBin -and (Remove-ExactFile (Join-Path $pipxBin 'sneck.cmd') @($OldAliasContent))) { $removed = $true }
    }
    if (-not $Method -or $Method -eq 'venv') {
        $ErrorActionPreference = 'Stop'
        # The earlier app folder too, when the default location was asked for.
        if ($Prefix -eq $DefaultPrefix -and (Test-Path -LiteralPath $OldAppDir) -and
            -not (Test-LinkedItem $OldAppDir) -and -not (Test-LinkedItem $AppDir)) {
            if (Remove-OwnedVenv $OldPrefix $OldAppDir) { $removed = $true }
        }
        if (Remove-OwnedVenv $Prefix $AppDir) { $removed = $true }
    }
    if (-not $removed) { Say 'nothing installed by this script was found' }
    elseif ($DryRun) { Say 'dry run: nothing was changed' }
    else { Say "removed. Your skills and the manager's data directory were not touched." }
    return
}

$OldOwned = ($Prefix -eq $DefaultPrefix) -and (Test-OwnedVenv $OldPrefix)
if (-not $Method) {
    if ($OldOwned -or (Test-OwnedVenv $Prefix)) { $Method = 'venv' }
    elseif ((Have 'uv') -and ((Test-UvHoldsDist $Dist) -or (Test-UvHoldsDist $OldDist))) { $Method = 'uv' }
    elseif ((Have 'pipx') -and ((Test-PipxHoldsDist $Dist) -or (Test-PipxHoldsDist $OldDist))) { $Method = 'pipx' }
    elseif (Have 'uv') { $Method = 'uv' }
    elseif (Have 'pipx') { $Method = 'pipx' }
    else { $Method = 'venv' }
}
if ($Method -eq 'uv') {
    if (-not (Have 'uv')) { Fail 'uv is not on PATH' }
    $MethodBin = Get-UvBinDir
    if (-not $MethodBin) { Fail "could not find uv's bin folder" }
    $conflict = Test-UvConflict $MethodBin
    if ($conflict) {
        if ($ExplicitMethod) {
            Fail "$conflict is another program, not Sneck's; uv --force would overwrite it. Remove it or choose -Method venv."
        }
        Say "warning: $conflict is another program, not Sneck's; using the private virtual environment method so it is not replaced"
        $Method = 'venv'
        $MethodBin = $null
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
    }
}
Say "installing $Spec with $Method"

switch ($Method) {
    'uv' {
        $uvArgs = @('tool', 'install', '--force', '--python', '>=3.11')
        if ($WithTiktoken) { $uvArgs += @('--with', 'tiktoken') }
        $hadOld = Test-UvHoldsDist $OldDist
        $oldNames = @(Get-UvOldCommands)
        Invoke-Step 'uv' ($uvArgs + @($Spec)) 'uv tool install'
        $CommandDir = $MethodBin
        $installed = Get-Exe $MethodBin $Sneck
        Test-ToolLauncher $installed
        if ($hadOld -and ($DryRun -or (Test-UvHoldsDist $Dist))) {
            Say 'replacing the earlier install'
            Invoke-Step 'uv' @('tool', 'uninstall', $OldDist) 'uv tool uninstall'
            # Should the removal have taken the command with it, put it back.
            if (-not $DryRun -and -not (Test-PlainFile (Get-Exe $MethodBin $Sneck))) {
                Invoke-Step 'uv' ($uvArgs + @($Spec)) 'uv tool install'
                $installed = Get-Exe $MethodBin $Sneck
                Test-ToolLauncher $installed
            }
        }
        Remove-OldToolCommands $MethodBin $oldNames
    }
    'pipx' {
        $python = Find-Python
        $pipxArgs = @('install', '--force')
        if ($python) { $pipxArgs += @('--python', $python) }
        $hadOld = Test-PipxHoldsDist $OldDist
        $oldNames = @(@($OldCommand, $OlderCommand) | Where-Object { Test-PipxProvides $PipxVenvs $_ })
        Invoke-Step 'pipx' ($pipxArgs + @($Spec)) 'pipx install'
        $CommandDir = $MethodBin
        $installed = Get-Exe $MethodBin $Sneck
        Test-ToolLauncher $installed
        if ($hadOld -and ($DryRun -or (Test-PipxHoldsDist $Dist))) {
            Say 'replacing the earlier install'
            Invoke-Step 'pipx' @('uninstall', $OldDist) 'pipx uninstall'
            # Should the removal have taken the command with it, put it back.
            if (-not $DryRun -and -not (Test-PlainFile (Get-Exe $MethodBin $Sneck))) {
                Invoke-Step 'pipx' ($pipxArgs + @($Spec)) 'pipx install'
                $installed = Get-Exe $MethodBin $Sneck
                Test-ToolLauncher $installed
            }
        }
        if ($WithTiktoken) { Invoke-Step 'pipx' @('inject', $Dist, 'tiktoken') 'pipx inject' }
        Remove-OldToolCommands $MethodBin $oldNames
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
        $mutex = Open-VenvLock $Prefix
        try {
            # Moving to the new folder keeps the optional package the old one had.
            if ($OldOwned -and (Test-VenvHasDist 'tiktoken' $OldPrefix)) { $WithTiktoken = $true }
            $current = Get-PathItem $Prefix
            if ($current) {
                if ($current -isnot [System.IO.DirectoryInfo] -or ($current.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
                    Fail "$Prefix is not an ordinary directory; choose another -Prefix"
                }
                if (-not (Test-MarkedVenv $Prefix)) {
                    if (-not (Test-LegacyVenv $Prefix)) { Fail "$Prefix does not belong to Sneck; choose another -Prefix" }
                    Write-VenvOwner
                }
                if (-not $DryRun -and -not (Test-VenvHealthy)) {
                    Say "rebuilding the virtual environment in $Prefix"
                    Clear-Venv $Prefix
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
            $pipArgs = @('-m', 'pip', 'install', '--upgrade', '--disable-pip-version-check')
            # main keeps its version number between releases, so pip would keep an older copy.
            if ($Spec -eq $SourceArchive) { $pipArgs += '--force-reinstall' }
            $pipArgs += $Spec
            if ($WithTiktoken) { $pipArgs += 'tiktoken' }
            Invoke-Step $venvPython $pipArgs "installing $Spec with pip"
            # The command is checked inside the environment before any launcher changes.
            if (-not (Test-VenvLauncher (Get-Exe $bin $Sneck))) {
                Say 'self-check failed; reinstalling once with --force-reinstall'
                Invoke-Step $venvPython ($pipArgs + @('--force-reinstall')) "reinstalling $Spec with pip"
                if (-not (Test-VenvLauncher (Get-Exe $bin $Sneck))) { Fail "self-check failed after reinstalling $Spec with $Method" }
            }
            Update-OldDist $venvPython (Get-Exe $bin $Sneck)
            $installed = Get-Exe $bin $Sneck
            Install-VenvLauncher
            foreach ($scripts in @((Join-Path $Prefix 'Scripts'), (Join-Path $Prefix 'bin'))) {
                [void] (Remove-ExactFile (Join-Path $scripts 'sneck.cmd') @($OldAliasContent))
            }
            [void] (Remove-VenvLaunchers $AppDir $Prefix @($OldCommand))
            Rename-Record $Prefix $VenvOwner $OldVenvOwner
            Rename-Record $PythonDir $PythonOwner $OldPythonOwner
            $CommandDir = Join-Path $AppDir 'bin'
            if (-not $DryRun) {
                $installedVersion = & $installed --version
                if ($LASTEXITCODE -ne 0) { Fail "$installed failed its version check" }
                Say "installed: $installedVersion"
            }
            Remove-OldApp
        } finally { Close-VenvLock $mutex }
    }
}

if ($DryRun) { Say 'dry run: nothing was changed'; return }

if ($Method -ne 'venv') {
    Say ('installed: ' + (& $installed --version))
}
$foundSneck = Get-CommandSource $Sneck
if ($foundSneck -and -not (Test-CommandOurs $Sneck $CommandDir)) {
    Say "warning: sneck on your PATH is $foundSneck, another program; the terminal will run $foundSneck"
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
if (Test-CommandOurs $Sneck $CommandDir) {
    $next = 'sneck webui'
} else {
    $launcher = $(if ($Method -eq 'venv') { Join-Path $CommandDir 'sneck.cmd' } else { $installed })
    $next = '& "' + $launcher + '" webui'
}
Say "next step: run $next to open the local web app"
