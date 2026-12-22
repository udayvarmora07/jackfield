#!/bin/sh
# One-command installer for Sneck, formerly Jackfield and Skills Manager.
# PyPI package: sneck. Releases up to 1.0.2 are called skill-control-plane; an
# install of that name is replaced, never left beside the new one.
#
#   curl -fsSL https://raw.githubusercontent.com/udayvarmora07/sneck/main/install.sh | sh
#
# Pass options after `sh -s --`, for example:
#
#   curl -fsSL .../install.sh | sh -s -- --with-tiktoken
#   curl -fsSL .../install.sh | sh -s -- --uninstall
#
# What it does, in order of preference:
#   1. `uv tool install`  when uv is on PATH (uv also supplies Python >= 3.11),
#   2. `pipx install`     when pipx is on PATH,
#   3. a private virtual environment plus links in ~/.local/bin, using a Python
#      >= 3.11 it finds. When no suitable Python is found it downloads a
#      private CPython from python-build-standalone (about 20-32 MB, SHA-256
#      checked) into ~/.local/share/sneck-app/python. An install that already
#      lives in ~/.local/share/skill-control-plane stays there.
#
# It also creates a `sneck` alias beside `skills-mgr` when the installed
# release does not ship a `sneck` command yet.
#
# What it never does: run as root on purpose, edit your shell start-up files,
# download another installer (it may download Python itself), or touch your
# skills or the manager's data directory (~/.local/share/sneck, or an existing
# ~/.local/share/jackfield or ~/.local/share/skills-manager).
# Uninstall leaves that data in place.
#
# The whole script is a function called on the last line, so a download cut
# short cannot run half of it.

set -eu

# Where new folders are group-writable by default (umask 002, common on Ubuntu),
# this script, uv and pipx would create ~/.local/share that way, and Sneck
# refuses to keep its data there. A stricter umask is kept as it is.
umask g-w,o-w

NEW_DIST="sneck"
# Releases up to 1.0.2.
OLD_DIST="skill-control-plane"
DIST=$NEW_DIST
OTHER_DIST=$OLD_DIST
COMMAND="skills-mgr"
SNECK="sneck"
LEGACY_COMMAND="jackfield"
SOURCE_ARCHIVE="https://github.com/udayvarmora07/sneck/archive/refs/heads/main.tar.gz"
# Ownership records already on users' disks. Changing them would orphan them.
VENV_OWNER="skill-control-plane venv 1"
PYTHON_OWNER="skill-control-plane python 1"
PYTHON_VERSION="3.13.18"
PYTHON_RELEASE="20261215"
PYTHON_BASE_URL="https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_RELEASE/cpython-$PYTHON_VERSION%2B$PYTHON_RELEASE"

usage() {
    cat <<'EOF'
Install Sneck in one step. For releases that do not ship a `sneck` command
yet, the installer creates a `sneck` alias beside `skills-mgr`.

Usage: install.sh [options]

  --method M        uv, pipx or venv (default: reuse an existing install, else the first available)
  --version V       install this PyPI release instead of the latest
                    (1.0.2 and earlier install as skill-control-plane)
  --source          install the current GitHub main branch instead of PyPI
  --from SPEC       install from any pip spec: a local checkout, a URL, a wheel
  --with-tiktoken   also install tiktoken for exact token counts
                    (it downloads one encoding file the first time it is used)
  --prefix DIR      venv method: where the environment lives
                    (default: $XDG_DATA_HOME/sneck-app/venv)
  --bin-dir DIR     venv method: where the sneck and skills-mgr links go
                    (default: ~/.local/bin)
  --dry-run         print the commands and the Python download step, change nothing
  --uninstall       remove what this script installed (your skills stay)
  -h, --help        show this help

The venv method downloads a private Python 3.13 (about 20-32 MB) when no
Python 3.11 or newer with venv and pip is available.

Environment: SKILLS_MGR_INSTALL_METHOD, SKILLS_MGR_INSTALL_PREFIX and
SKILLS_MGR_INSTALL_BIN_DIR set the same defaults as the options above.
EOF
}

say() { printf '%s\n' "sneck install: $*"; }
err() { printf '%s\n' "sneck install: $*" >&2; }
die() { printf '%s\n' "sneck install: error: $*" >&2; exit 1; }

quote_sh() {
    printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
}

quote_fish() {
    printf "'%s'" "$(printf '%s' "$1" | sed "s/[\\\\']/\\\\&/g")"
}

escape_double() {
    printf '%s' "$1" | sed 's/[\\"$`]/\\&/g'
}

# Print a command quoted, then run it unless this is a dry run.
run() {
    printf '+'
    for arg in "$@"; do
        case "$arg" in
            *[!A-Za-z0-9_./:=+@%^,-]*|'') printf " '%s'" "$(printf '%s' "$arg" | sed "s/'/'\\\\''/g")" ;;
            *) printf ' %s' "$arg" ;;
        esac
    done
    printf '\n'
    if [ "$DRY_RUN" = 0 ]; then
        "$@"
    fi
}

have() { command -v "$1" >/dev/null 2>&1; }

file_matches() {
    [ ! -L "$1" ] && [ -f "$1" ] || return 1
    actual=$(cat "$1"; printf x)
    expected=$(printf '%s\n' "$2"; printf x)
    [ "$actual" = "$expected" ]
}

canonical_path() {
    dir=$(dirname "$1")
    if [ -d "$dir" ]; then
        dir=$(cd "$dir" && pwd -P)
    fi
    printf '%s/%s' "$dir" "${1##*/}"
}

same_path() {
    [ "$(canonical_path "$1")" = "$(canonical_path "$2")" ]
}

path_under() {
    case "$(canonical_path "$1")" in
        "$(canonical_path "$2")"/*) return 0 ;;
    esac
    return 1
}

path_has_dir() {
    want=$(canonical_path "$1")
    rest=${PATH:-}
    while [ -n "$rest" ]; do
        case "$rest" in
            *:*) entry=${rest%%:*}; rest=${rest#*:} ;;
            *) entry=$rest; rest="" ;;
        esac
        [ -n "$entry" ] || entry="$(pwd)"
        if [ "$(canonical_path "$entry")" = "$want" ]; then
            return 0
        fi
    done
    return 1
}

resolve_path() {
    path=$1
    count=0
    while [ -L "$path" ] && [ "$count" -lt 20 ]; do
        target=$(readlink "$path") || break
        case "$target" in
            /*) path=$target ;;
            *) path="$(dirname "$path")/$target" ;;
        esac
        count=$((count + 1))
    done
    printf '%s' "$path"
}

python_ok() {
    "$1" -c 'import sys, ensurepip, venv, ssl, sqlite3; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1
}

macos_python_blocked() {
    [ "$(uname -s 2>/dev/null || true)" = Darwin ] || return 1
    [ "$(resolve_path "$1")" = /usr/bin/python3 ] || return 1
    ! xcode-select -p >/dev/null 2>&1
}

find_python() {
    for candidate in python3.14 python3.13 python3.12 python3.11 python3 python; do
        have "$candidate" || continue
        path=$(command -v "$candidate") || continue
        if macos_python_blocked "$path"; then
            continue
        fi
        if python_ok "$path"; then
            printf '%s\n' "$path"
            return 0
        fi
    done
    return 1
}

python_triple() {
    os=$(uname -s 2>/dev/null || true)
    arch=$(uname -m 2>/dev/null || true)
    case "$os" in
        Darwin)
            case "$arch" in
                arm64|aarch64) printf '%s' aarch64-apple-darwin ;;
                x86_64) printf '%s' x86_64-apple-darwin ;;
                *) return 1 ;;
            esac ;;
        Linux)
            case "$arch" in
                x86_64|amd64) arch=x86_64 ;;
                aarch64|arm64) arch=aarch64 ;;
                *) return 1 ;;
            esac
            libc=gnu
            if [ -e /lib/ld-musl-x86_64.so.1 ] || [ -e /lib/ld-musl-aarch64.so.1 ]; then
                libc=musl
            elif have ldd && (ldd --version 2>&1 || true) | grep -qi musl; then
                libc=musl
            fi
            printf '%s-unknown-linux-%s' "$arch" "$libc" ;;
        *) return 1 ;;
    esac
}

python_sha256() {
    case "$1" in
        aarch64-apple-darwin) printf '%s' d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8 ;;
        x86_64-apple-darwin) printf '%s' f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0 ;;
        aarch64-unknown-linux-gnu) printf '%s' 6ba18019c976442543df14609e3c8d32943a85dff417900cea3fc9290a61748d ;;
        x86_64-unknown-linux-gnu) printf '%s' ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7 ;;
        aarch64-unknown-linux-musl) printf '%s' 4e693dc43ad086c61369faea8cb04d71fd146bf0b1b886a65f74ad26910046a8 ;;
        x86_64-unknown-linux-musl) printf '%s' f093e613b828749f8c2bfc7eee4196a0bb1f45604f505d98a48ebe1d4d536f1d ;;
        aarch64-pc-windows-msvc) printf '%s' 5c4f730b340221d5513ca9f6490d85e987b7ea295287534bd03a5b4712e0b6db ;;
        x86_64-pc-windows-msvc) printf '%s' 8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932 ;;
        i686-pc-windows-msvc) printf '%s' 11d7d3466da93ecad087bf3a4ea53d3038d28a80a211f7e922526c99300e697b ;;
        *) return 1 ;;
    esac
}

sha256_of() {
    if have sha256sum; then
        sha256sum "$1" | { read -r sum _; printf '%s' "$sum"; }
    elif have shasum; then
        shasum -a 256 "$1" | { read -r sum _; printf '%s' "$sum"; }
    elif have openssl; then
        openssl dgst -sha256 "$1" | { read -r _ sum; printf '%s' "$sum"; }
    else
        return 1
    fi
}

python_marked() {
    file_matches "$PYTHON_DIR/.skills-manager-install" "$PYTHON_OWNER"
}

python_bin_path() { printf '%s/bin/python3' "$PYTHON_DIR"; }

python_usable() {
    [ -f "$1" ] && [ -x "$1" ] && python_ok "$1"
}

# A folder is a leftover only if this script's own process number is in its name
# and that process has ended; a set-aside Python must also carry our record.
python_leftover() {
    pl_pid=${1##*.}
    case "$pl_pid" in ''|*[!0-9]*) return 1 ;; esac
    [ -d "$1" ] && [ ! -L "$1" ] || return 1
    if [ "$pl_pid" != "$$" ] && kill -0 "$pl_pid" 2>/dev/null; then return 1; fi
    case "$1" in
        */.python.sneck-old.*) file_matches "$1/.skills-manager-install" "$PYTHON_OWNER" ;;
    esac
}

cleanup_python_leftovers() {
    parent=$1
    for leftover in "$parent"/.python.sneck-tmp.* "$parent"/.python.sneck-old.*; do
        if python_leftover "$leftover"; then rm -rf "$leftover"; fi
    done
}

# An interrupted replacement can leave only the set-aside copy: put it back.
recover_python() {
    if [ -e "$PYTHON_DIR" ] || [ -L "$PYTHON_DIR" ]; then return 0; fi
    for leftover in "$(dirname "$PYTHON_DIR")"/.python.sneck-old.*; do
        if python_leftover "$leftover" && mv "$leftover" "$PYTHON_DIR"; then return 0; fi
    done
}

previous_version_present() {
    case "$METHOD" in
        venv)
            [ -x "$BIN_DIR/$COMMAND" ] && "$BIN_DIR/$COMMAND" --version >/dev/null 2>&1
            ;;
        uv|pipx)
            [ -n "${METHOD_BIN:-}" ] && [ -x "$METHOD_BIN/$COMMAND" ] &&
                "$METHOD_BIN/$COMMAND" --version >/dev/null 2>&1
            ;;
        *) return 1 ;;
    esac
}

fail_install() {
    status=$1
    what=$2
    err "error: $what failed (exit status $status)."
    if previous_version_present; then
        err "the previous version is still installed."
    fi
    err "run the same command again to retry. If this machine is offline or needs a proxy, check your network settings first."
    exit "$status"
}

download_python() {
    if [ "$DRY_RUN" = 0 ]; then recover_python; fi
    if [ "$DRY_RUN" = 0 ] && [ -L "$PYTHON_DIR" ]; then
        die "$PYTHON_DIR is a link; choose another data directory"
    fi
    if [ "$DRY_RUN" = 0 ] && [ -e "$PYTHON_DIR" ]; then
        if python_marked && python_usable "$(python_bin_path)"; then
            cleanup_python_leftovers "$(dirname "$PYTHON_DIR")"
            PYTHON=$(python_bin_path)
            say "using private Python in $PYTHON_DIR"
            return 0
        fi
        if ! python_marked; then
            die "$PYTHON_DIR exists and was not installed by this script; move it or choose another XDG_DATA_HOME"
        fi
    fi
    triple=$(python_triple) || die "no Python 3.11 or newer found, and this operating system or CPU is unknown. Install Python 3.11 or newer by hand, or install uv (https://docs.astral.sh/uv/) and run this script again."
    sha=$(python_sha256 "$triple") || die "no Python 3.11 or newer found, and this operating system or CPU is unknown. Install Python 3.11 or newer by hand, or install uv (https://docs.astral.sh/uv/) and run this script again."
    url="$PYTHON_BASE_URL-$triple-install_only_stripped.tar.gz"
    say "no Python 3.11 or newer found"
    say "downloading Python $PYTHON_VERSION (about 20-32 MB) from $url"
    say "into $PYTHON_DIR"
    if [ "$DRY_RUN" = 1 ]; then
        say "dry run: would verify SHA-256 $sha and extract Python into $PYTHON_DIR"
        PYTHON=$(python_bin_path)
        return 0
    fi
    if ! have curl && ! have wget; then
        die "no Python 3.11 or newer found and no download tool (curl or wget) is available. Install Python 3.11 or newer, or install uv (https://docs.astral.sh/uv/) and run this script again."
    fi
    if ! have sha256sum && ! have shasum && ! have openssl; then
        die "no Python 3.11 or newer found and no checksum tool (sha256sum, shasum or openssl) is available; nothing was downloaded."
    fi
    if ! have tar; then
        die "no Python 3.11 or newer found and tar is not available; nothing was downloaded."
    fi
    parent=$(dirname "$PYTHON_DIR")
    run mkdir -p "$parent"
    cleanup_python_leftovers "$parent"
    tmp="$parent/.python.sneck-tmp.$$"
    (umask 077; mkdir "$tmp") || die "could not create a temporary folder next to $PYTHON_DIR"
    archive="$tmp/python.tar.gz"
    if have curl; then
        if curl -fsSL -o "$archive" "$url"; then :; else
            status=$?
            rm -rf "$tmp"
            fail_install "$status" "downloading Python"
        fi
    else
        if wget -q -O "$archive" "$url"; then :; else
            status=$?
            rm -rf "$tmp"
            fail_install "$status" "downloading Python"
        fi
    fi
    actual=$(sha256_of "$archive" || true)
    if [ "$actual" != "$sha" ]; then
        rm -rf "$tmp"
        die "checksum mismatch for Python $PYTHON_VERSION; expected $sha but got ${actual:-nothing}. Nothing was installed."
    fi
    if tar -xzf "$archive" -C "$tmp"; then :; else
        status=$?
        rm -rf "$tmp"
        fail_install "$status" "extracting Python"
    fi
    rm -f "$archive"
    extracted="$tmp/python"
    if [ ! -d "$extracted" ] || ! python_usable "$extracted/bin/python3"; then
        rm -rf "$tmp"
        die "the downloaded Python archive did not contain a working interpreter; nothing was installed."
    fi
    (umask 077; printf '%s\n' "$PYTHON_OWNER" > "$extracted/.skills-manager-install") || {
        rm -rf "$tmp"
        die "could not record ownership of the downloaded Python"
    }
    if [ -e "$PYTHON_DIR" ]; then
        old="$parent/.python.sneck-old.$$"
        mv "$PYTHON_DIR" "$old" || { rm -rf "$tmp"; die "could not replace $PYTHON_DIR"; }
        if mv "$extracted" "$PYTHON_DIR"; then
            rm -rf "$old"
        else
            mv "$old" "$PYTHON_DIR" 2>/dev/null || true
            rm -rf "$tmp"
            die "could not move the downloaded Python into $PYTHON_DIR"
        fi
    else
        if ! mv "$extracted" "$PYTHON_DIR"; then
            rm -rf "$tmp"
            die "could not move the downloaded Python into $PYTHON_DIR"
        fi
    fi
    rm -rf "$tmp"
    PYTHON=$(python_bin_path)
    say "using Python $PYTHON_VERSION from $PYTHON_DIR"
}

ensure_python() {
    if PYTHON=$(find_python); then
        say "using $PYTHON"
        return 0
    fi
    PYTHON=""
    download_python
}

pick_method() {
    if [ -n "$METHOD" ]; then
        return 0
    fi
    if [ ! -L "$PREFIX" ] && { marked_venv || legacy_venv; }; then
        METHOD=venv
    elif have uv && { uv_holds "$DIST" || uv_holds "$OTHER_DIST"; }; then
        METHOD=uv
    elif have pipx && { pipx_holds "$DIST" || pipx_holds "$OTHER_DIST"; }; then
        METHOD=pipx
    elif have uv; then
        METHOD=uv
    elif have pipx; then
        METHOD=pipx
    else
        METHOD=venv
    fi
}

venv_bin() {
    # Windows-style layouts (Git Bash, MSYS) put scripts in Scripts/.
    if [ -d "$PREFIX/Scripts" ] && [ ! -d "$PREFIX/bin" ]; then
        printf '%s' "$PREFIX/Scripts"
    else
        printf '%s' "$PREFIX/bin"
    fi
}

venv_python() { printf '%s/python' "$(venv_bin)"; }

venv_healthy() {
    [ ! -L "$PREFIX/pyvenv.cfg" ] && [ -f "$PREFIX/pyvenv.cfg" ] || return 1
    py=$(venv_python)
    [ -f "$py" ] && [ -x "$py" ] || return 1
    "$py" -c 'import pip' >/dev/null 2>&1
}

owned_launcher() {
    [ -L "$link" ] || return 1
    target_path=$(readlink "$link") || return 1
    case "$target_path" in
        "$PREFIX/bin/$COMMAND"|"$PREFIX/Scripts/$COMMAND") return 0 ;;
    esac
    return 1
}

owned_link_for() {
    ol_name=$1
    ol_path="$BIN_DIR/$ol_name"
    [ -L "$ol_path" ] || return 1
    ol_target=$(readlink "$ol_path") || return 1
    case "$ol_target" in
        "$PREFIX/bin/$ol_name"|"$PREFIX/Scripts/$ol_name") return 0 ;;
    esac
    if [ "$ol_name" = "$SNECK" ] && [ "$ol_target" = "$COMMAND" ]; then
        return 0
    fi
    return 1
}

venv_config() {
    [ ! -L "$PREFIX/pyvenv.cfg" ] && [ -f "$PREFIX/pyvenv.cfg" ]
}

marked_venv() {
    file_matches "$marker" "$VENV_OWNER"
}

legacy_venv() {
    venv_config && owned_launcher && [ ! -L "$target_path" ] && [ -f "$target_path" ] && [ -x "$target_path" ] || return 1
    [ "$PREFIX" = "$DEFAULT_PREFIX" ] || holds_only_sneck
}

# Early installers left no ownership record. Outside the default folder, only an
# environment that holds Sneck and nothing but its own dependencies counts as
# ours, so a project's own environment is never rebuilt or removed.
holds_only_sneck() {
    hs_found=1
    for hs_info in "$PREFIX"/lib*/python*/site-packages/*.dist-info; do
        [ -d "$hs_info" ] || continue
        hs_name=${hs_info##*/}
        case "$hs_name" in
            skill_control_plane-*|sneck-*)
                case "$hs_name" in
                    sneck-*) hs_dist=$NEW_DIST ;;
                    *) hs_dist=$OLD_DIST ;;
                esac
                [ ! -L "$hs_info" ] && [ ! -L "$hs_info/METADATA" ] &&
                    grep -qx "Name: $hs_dist" "$hs_info/METADATA" 2>/dev/null || return 1
                hs_found=0 ;;
            pip-*|setuptools-*|wheel-*) ;;
            tiktoken-*|regex-*|requests-*|urllib3-*|certifi-*|idna-*|charset_normalizer-*) ;;
            *) return 1 ;;
        esac
    done
    return "$hs_found"
}

check_venv_links() {
    if [ -L "$link" ]; then
        owned_launcher || die "$link points to a different installation; pass --bin-dir"
    elif [ -e "$link" ]; then
        die "$link exists and is not a link; remove it or pass --bin-dir"
    fi
    if [ -e "$BIN_DIR/$SNECK" ] || [ -L "$BIN_DIR/$SNECK" ]; then
        if ! owned_link_for "$SNECK"; then
            SNECK_AVAILABLE=0
            say "warning: $BIN_DIR/$SNECK is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
        fi
    fi
    if [ -e "$BIN_DIR/$LEGACY_COMMAND" ] || [ -L "$BIN_DIR/$LEGACY_COMMAND" ]; then
        if ! owned_link_for "$LEGACY_COMMAND"; then
            say "warning: $BIN_DIR/$LEGACY_COMMAND is another program, not Sneck; it will not be replaced."
        fi
    fi
}

mark_venv() {
    say "recording virtual environment ownership in $marker"
    if [ "$DRY_RUN" = 0 ]; then
        (umask 077; set -C; printf '%s\n' "$VENV_OWNER" > "$marker")
    fi
}

clear_venv() {
    for entry in "$PREFIX"/* "$PREFIX"/.[!.]* "$PREFIX"/..?*; do
        [ -e "$entry" ] || [ -L "$entry" ] || continue
        [ "$entry" = "$marker" ] && continue
        run rm -rf "$entry"
    done
}

cleanup_lock() {
    if [ -n "${lock_dir:-}" ] && [ -d "$lock_dir" ]; then
        rm -f "$lock_dir/pid" 2>/dev/null || true
        rmdir "$lock_dir" 2>/dev/null || true
    fi
}

lock_venv() {
    [ "$DRY_RUN" = 0 ] || return 0
    lock_dir="$PREFIX.skills-manager-lock"
    if mkdir "$lock_dir" 2>/dev/null; then
        printf '%s\n' "$$" > "$lock_dir/pid"
        trap 'cleanup_lock' EXIT
        trap 'exit 1' HUP INT TERM
        return 0
    fi
    if [ ! -d "$lock_dir" ] || [ -L "$lock_dir" ]; then
        die "could not lock $PREFIX; $lock_dir is not a lock folder"
    fi
    pid_file="$lock_dir/pid"
    if [ -L "$pid_file" ] || [ ! -f "$pid_file" ]; then
        die "could not lock $PREFIX; check for another installer using this directory. If none is running, remove the empty lock folder with: rmdir $(quote_sh "$lock_dir")"
    fi
    pid=$(cat "$pid_file" 2>/dev/null || true)
    case "$pid" in
        ''|*[!0-9]*)
            die "could not lock $PREFIX; check for another installer using this directory. If none is running, remove the lock folder with: rmdir $(quote_sh "$lock_dir")" ;;
    esac
    if kill -0 "$pid" 2>/dev/null; then
        die "could not lock $PREFIX; another installer (pid $pid) is using this directory"
    fi
    stale="$lock_dir.stale.$$"
    if ! mv "$lock_dir" "$stale" 2>/dev/null; then
        die "could not lock $PREFIX; another installer took over the lock"
    fi
    moved_pid=$(cat "$stale/pid" 2>/dev/null || true)
    if [ "$moved_pid" != "$pid" ]; then
        mv "$stale" "$lock_dir" 2>/dev/null || true
        die "could not lock $PREFIX; another installer is using this directory"
    fi
    rm -rf "$stale"
    if mkdir "$lock_dir" 2>/dev/null; then
        printf '%s\n' "$$" > "$lock_dir/pid"
        trap 'cleanup_lock' EXIT
        trap 'exit 1' HUP INT TERM
        return 0
    fi
    die "could not lock $PREFIX; another installer is using this directory"
}

uv_bin_dir() {
    dir=$(uv tool dir --bin 2>/dev/null) || return 1
    [ -n "$dir" ] || return 1
    printf '%s' "$dir"
}

uv_holds() {
    uv tool list 2>/dev/null | grep -q "^$1 "
}

uv_listed_commands() {
    inside=0
    uv tool list 2>/dev/null | while IFS= read -r line; do
        case "$line" in
            "$DIST "*) inside=1 ;;
            -*)
                if [ "${inside:-0}" = 1 ]; then
                    printf '%s\n' "${line#- }"
                fi ;;
            *) inside=0 ;;
        esac
    done
}

is_ours_uv_path() {
    path=$1
    name=$2
    tools=$3
    if [ "$name" = "$SNECK" ] && [ -L "$path" ] && [ "$(readlink "$path" 2>/dev/null || true)" = "$COMMAND" ]; then
        return 0
    fi
    if [ -L "$path" ]; then
        target=$(readlink "$path" 2>/dev/null || true)
        if [ -n "$target" ] && { path_under "$target" "$tools/$NEW_DIST" ||
            path_under "$target" "$tools/$OLD_DIST"; }; then
            return 0
        fi
    fi
    return 1
}

uv_conflict() {
    bin=$1
    tools=$2
    for name in "$SNECK" "$COMMAND" "$LEGACY_COMMAND"; do
        path="$bin/$name"
        if [ -e "$path" ] || [ -L "$path" ]; then
            if ! is_ours_uv_path "$path" "$name" "$tools"; then
                printf '%s' "$path"
                return 0
            fi
        fi
    done
    return 1
}

ensure_uv_links() {
    bin=$1
    tools=$2
    if [ "$DRY_RUN" = 0 ]; then
        [ -f "$bin/$COMMAND" ] && [ -x "$bin/$COMMAND" ] || die "the package did not install a $COMMAND launcher"
    fi
    real="$tools/$DIST/bin/$SNECK"
    provides_sneck=0
    if uv_listed_commands | grep -qx "$SNECK"; then
        provides_sneck=1
    elif [ -f "$real" ] && [ -x "$real" ]; then
        provides_sneck=1
    fi
    if [ "$provides_sneck" = 1 ]; then
        if [ -L "$bin/$SNECK" ] && [ "$(readlink "$bin/$SNECK" 2>/dev/null || true)" = "$COMMAND" ]; then
            if [ "$DRY_RUN" = 0 ] && [ -f "$real" ]; then
                run rm -f "$bin/$SNECK"
                run ln -s "$real" "$bin/$SNECK"
            fi
        elif [ ! -e "$bin/$SNECK" ] && [ ! -L "$bin/$SNECK" ]; then
            if [ "$DRY_RUN" = 0 ] && [ -f "$real" ]; then
                run ln -s "$real" "$bin/$SNECK"
            fi
        fi
        SNECK_AVAILABLE=1
    else
        if [ ! -e "$bin/$SNECK" ] && [ ! -L "$bin/$SNECK" ]; then
            run ln -s "$COMMAND" "$bin/$SNECK"
            SNECK_AVAILABLE=1
        elif [ -L "$bin/$SNECK" ] && [ "$(readlink "$bin/$SNECK" 2>/dev/null || true)" = "$COMMAND" ]; then
            SNECK_AVAILABLE=1
        elif is_ours_uv_path "$bin/$SNECK" "$SNECK" "$tools"; then
            SNECK_AVAILABLE=1
        else
            SNECK_AVAILABLE=0
            say "warning: $bin/$SNECK is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
        fi
    fi
}

install_uv() {
    set -- uv tool install --force --python '>=3.11'
    if [ "$WITH_TIKTOKEN" = 1 ]; then
        set -- "$@" --with tiktoken
    fi
    set -- "$@" "$SPEC"
    had_other=0
    if uv_holds "$OTHER_DIST"; then had_other=1; fi
    if run "$@"; then :; else status=$?; fail_install "$status" "uv tool install"; fi
    if [ "$had_other" = 1 ] && { [ "$DRY_RUN" = 1 ] || uv_holds "$DIST"; }; then
        say "replacing the earlier $OTHER_DIST install"
        if run uv tool uninstall "$OTHER_DIST"; then :; else status=$?; fail_install "$status" "uv tool uninstall"; fi
        # uv removes the earlier tool's commands by name, including the ones
        # this install just took over, so put them back.
        if run "$@"; then :; else status=$?; fail_install "$status" "uv tool install"; fi
    fi
    LAUNCHER="$METHOD_BIN/$COMMAND"
    ensure_uv_links "$METHOD_BIN" "$UV_TOOLS"
    if [ "$DRY_RUN" = 0 ]; then
        if ! self_check "$LAUNCHER"; then
            die "self-check failed after installing $SPEC with $METHOD"
        fi
    fi
}

pipx_bin_dir() {
    dir=$(pipx environment --value PIPX_BIN_DIR 2>/dev/null) || return 1
    [ -n "$dir" ] || return 1
    printf '%s' "$dir"
}

pipx_local_venvs() {
    dir=$(pipx environment --value PIPX_LOCAL_VENVS 2>/dev/null) || return 1
    [ -n "$dir" ] || return 1
    printf '%s' "$dir"
}

pipx_holds() {
    pipx list --short 2>/dev/null | grep -q "^$1 "
}

is_ours_pipx_path() {
    path=$1
    name=$2
    venvs=$3
    if [ "$name" = "$SNECK" ] && [ -L "$path" ] && [ "$(readlink "$path" 2>/dev/null || true)" = "$COMMAND" ]; then
        return 0
    fi
    if [ -L "$path" ]; then
        target=$(readlink "$path" 2>/dev/null || true)
        if [ -n "$target" ] && { path_under "$target" "$venvs/$NEW_DIST" ||
            path_under "$target" "$venvs/$OLD_DIST"; }; then
            return 0
        fi
    fi
    return 1
}

pipx_conflict() {
    bin=$1
    venvs=$2
    for name in "$SNECK" "$COMMAND" "$LEGACY_COMMAND"; do
        path="$bin/$name"
        if [ -e "$path" ] || [ -L "$path" ]; then
            if ! is_ours_pipx_path "$path" "$name" "$venvs"; then
                printf '%s' "$path"
                return 0
            fi
        fi
    done
    return 1
}

ensure_pipx_links() {
    bin=$1
    venvs=$2
    if [ "$DRY_RUN" = 0 ]; then
        [ -f "$bin/$COMMAND" ] && [ -x "$bin/$COMMAND" ] || die "the package did not install a $COMMAND launcher"
    fi
    real="$venvs/$DIST/bin/$SNECK"
    provides_sneck=0
    if [ -f "$real" ] && [ -x "$real" ]; then
        provides_sneck=1
    fi
    if [ "$provides_sneck" = 1 ]; then
        if [ -L "$bin/$SNECK" ] && [ "$(readlink "$bin/$SNECK" 2>/dev/null || true)" = "$COMMAND" ]; then
            if [ "$DRY_RUN" = 0 ]; then
                run rm -f "$bin/$SNECK"
                run ln -s "$real" "$bin/$SNECK"
            fi
        elif [ ! -e "$bin/$SNECK" ] && [ ! -L "$bin/$SNECK" ]; then
            if [ "$DRY_RUN" = 0 ]; then
                run ln -s "$real" "$bin/$SNECK"
            fi
        fi
        SNECK_AVAILABLE=1
    else
        if [ ! -e "$bin/$SNECK" ] && [ ! -L "$bin/$SNECK" ]; then
            run ln -s "$COMMAND" "$bin/$SNECK"
            SNECK_AVAILABLE=1
        elif [ -L "$bin/$SNECK" ] && [ "$(readlink "$bin/$SNECK" 2>/dev/null || true)" = "$COMMAND" ]; then
            SNECK_AVAILABLE=1
        elif is_ours_pipx_path "$bin/$SNECK" "$SNECK" "$venvs"; then
            SNECK_AVAILABLE=1
        else
            SNECK_AVAILABLE=0
            say "warning: $bin/$SNECK is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
        fi
    fi
}

install_pipx() {
    python=$(find_python) || python=""
    set -- pipx install --force
    if [ -n "$python" ]; then
        set -- "$@" --python "$python"
    fi
    set -- "$@" "$SPEC"
    had_other=0
    if pipx_holds "$OTHER_DIST"; then had_other=1; fi
    if run "$@"; then :; else status=$?; fail_install "$status" "pipx install"; fi
    if [ "$had_other" = 1 ] && { [ "$DRY_RUN" = 1 ] || pipx_holds "$DIST"; }; then
        say "replacing the earlier $OTHER_DIST install"
        if run pipx uninstall "$OTHER_DIST"; then :; else status=$?; fail_install "$status" "pipx uninstall"; fi
        # pipx keeps links this install took over. Where it removes commands
        # by name (copied launchers), put them back.
        if [ "$DRY_RUN" = 0 ] && [ ! -x "$METHOD_BIN/$COMMAND" ]; then
            if run "$@"; then :; else status=$?; fail_install "$status" "pipx install"; fi
        fi
    fi
    if [ "$WITH_TIKTOKEN" = 1 ]; then
        if run pipx inject "$DIST" tiktoken; then :; else status=$?; fail_install "$status" "pipx inject"; fi
    fi
    LAUNCHER="$METHOD_BIN/$COMMAND"
    ensure_pipx_links "$METHOD_BIN" "$PIPX_VENVS"
    if [ "$DRY_RUN" = 0 ]; then
        if ! self_check "$LAUNCHER"; then
            die "self-check failed after installing $SPEC with $METHOD"
        fi
    fi
}

ensure_venv_link() {
    ev_name=$1
    ev_target=$2
    ev_kind=${3:-real}
    ev_path="$BIN_DIR/$ev_name"
    if [ "$ev_kind" = alias ]; then
        if [ -L "$ev_path" ] && [ "$(readlink "$ev_path" 2>/dev/null || true)" = "$COMMAND" ]; then
            [ "$ev_name" = "$SNECK" ] && SNECK_AVAILABLE=1
            return 0
        fi
        if [ -e "$ev_path" ] || [ -L "$ev_path" ]; then
            if owned_link_for "$ev_name"; then
                run rm -f "$ev_path"
            else
                if [ "$ev_name" = "$SNECK" ]; then
                    SNECK_AVAILABLE=0
                    say "warning: $ev_path is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
                fi
                return 0
            fi
        fi
        run mkdir -p "$BIN_DIR"
        run ln -s "$COMMAND" "$ev_path"
        [ "$ev_name" = "$SNECK" ] && SNECK_AVAILABLE=1
        return 0
    fi
    if [ -L "$ev_path" ] && [ "$(readlink "$ev_path" 2>/dev/null || true)" = "$ev_target" ]; then
        [ "$ev_name" = "$SNECK" ] && SNECK_AVAILABLE=1
        return 0
    fi
    if [ -e "$ev_path" ] || [ -L "$ev_path" ]; then
        if owned_link_for "$ev_name"; then
            run rm -f "$ev_path"
        else
            if [ "$ev_name" = "$SNECK" ]; then
                SNECK_AVAILABLE=0
                say "warning: $ev_path is another program, not Sneck; it will not be replaced. Run skills-mgr instead."
            fi
            return 0
        fi
    fi
    run mkdir -p "$BIN_DIR"
    run ln -s "$ev_target" "$ev_path"
    [ "$ev_name" = "$SNECK" ] && SNECK_AVAILABLE=1
    return 0
}

ensure_venv_links() {
    bin=$(venv_bin)
    if [ "$DRY_RUN" = 1 ]; then
        if ! owned_link_for "$COMMAND"; then
            run mkdir -p "$BIN_DIR"
            run ln -s "$bin/$COMMAND" "$BIN_DIR/$COMMAND"
        fi
        run ln -s "$COMMAND" "$BIN_DIR/$SNECK"
        return 0
    fi
    [ -f "$bin/$COMMAND" ] && [ -x "$bin/$COMMAND" ] || die "the package did not install a $COMMAND launcher"
    if ! owned_link_for "$COMMAND"; then
        if [ -e "$BIN_DIR/$COMMAND" ] || [ -L "$BIN_DIR/$COMMAND" ]; then
            die "$BIN_DIR/$COMMAND exists and is not Sneck's; remove it or pass --bin-dir"
        fi
        run mkdir -p "$BIN_DIR"
        run ln -s "$bin/$COMMAND" "$BIN_DIR/$COMMAND"
    fi
    if [ -f "$bin/$SNECK" ] && [ -x "$bin/$SNECK" ]; then
        ensure_venv_link "$SNECK" "$bin/$SNECK"
    else
        ensure_venv_link "$SNECK" "$COMMAND" alias
    fi
    if [ -f "$bin/$LEGACY_COMMAND" ] && [ -x "$bin/$LEGACY_COMMAND" ]; then
        ensure_venv_link "$LEGACY_COMMAND" "$bin/$LEGACY_COMMAND"
    elif owned_link_for "$LEGACY_COMMAND"; then
        run rm -f "$BIN_DIR/$LEGACY_COMMAND"
    fi
}

venv_has_dist() {
    case "$1" in
        "$OLD_DIST") vh_name=skill_control_plane ;;
        *) vh_name=$1 ;;
    esac
    for vh_info in "$PREFIX"/lib*/python*/site-packages/"$vh_name"-*.dist-info \
        "$PREFIX"/Lib/site-packages/"$vh_name"-*.dist-info; do
        [ -d "$vh_info" ] && return 0
    done
    return 1
}

# Both package names ship the same commands. Keep only the one just installed.
# pip removes commands and files by name, so reinstall after removing the other
# one, and also when an earlier run stopped between those two steps.
replace_other_dist() {
    ro_python="$(venv_bin)/python"
    ro_reinstall=0
    if venv_has_dist "$OTHER_DIST" && { [ "$DRY_RUN" = 1 ] || venv_has_dist "$DIST"; }; then
        say "replacing the earlier $OTHER_DIST install"
        if run "$ro_python" -m pip uninstall -y --disable-pip-version-check "$OTHER_DIST"; then
            ro_reinstall=1
        else
            status=$?; fail_install "$status" "removing $OTHER_DIST with pip"
        fi
    fi
    if [ "$DRY_RUN" = 0 ] && venv_has_dist "$DIST" && [ ! -x "$(venv_bin)/$COMMAND" ]; then
        ro_reinstall=1
    fi
    [ "$ro_reinstall" = 1 ] || return 0
    if run "$ro_python" -m pip install --force-reinstall --no-deps --disable-pip-version-check "$SPEC"; then :; else
        status=$?; fail_install "$status" "reinstalling $SPEC with pip"
    fi
}

create_venv() {
    if run "$PYTHON" -m venv "$PREFIX"; then :; else status=$?; fail_install "$status" "creating the virtual environment"; fi
}

install_venv() {
    unset PYTHONHOME PYTHONPATH PIP_TARGET PIP_PREFIX PIP_ROOT
    export PIP_USER=0 PIP_NO_INPUT=1
    [ ! -L "$PREFIX" ] || die "$PREFIX is a link; choose a virtual environment directory"
    check_venv_links
    run mkdir -p "$(dirname "$PREFIX")"
    lock_venv
    ensure_python
    if [ -L "$PREFIX" ]; then
        die "$PREFIX is a link; choose a virtual environment directory"
    elif [ -e "$PREFIX" ]; then
        if marked_venv; then
            if [ "$DRY_RUN" = 0 ] && ! venv_healthy; then
                say "rebuilding the virtual environment in $PREFIX"
                clear_venv
                create_venv
            fi
        else
            if [ ! -d "$PREFIX" ] || ! venv_config; then
                die "$PREFIX exists and is not a virtual environment; refusing to touch it"
            fi
            legacy_venv || die "$PREFIX does not belong to Sneck; choose a different --prefix"
            mark_venv
            if [ "$DRY_RUN" = 0 ] && ! venv_healthy; then
                say "rebuilding the virtual environment in $PREFIX"
                clear_venv
                create_venv
            fi
        fi
    else
        run mkdir "$PREFIX"
        mark_venv
    fi
    if [ "$DRY_RUN" = 1 ]; then
        if ! venv_config; then
            run "$PYTHON" -m venv "$PREFIX"
        fi
    elif ! venv_config; then
        if [ -e "$PREFIX/pyvenv.cfg" ] || [ -L "$PREFIX/pyvenv.cfg" ]; then
            die "$PREFIX/pyvenv.cfg is not a regular file"
        fi
        create_venv
    fi
    bin=$(venv_bin)
    set -- "$bin/python" -m pip install --upgrade --disable-pip-version-check "$SPEC"
    if [ "$WITH_TIKTOKEN" = 1 ]; then
        set -- "$@" tiktoken
    fi
    if run "$@"; then :; else status=$?; fail_install "$status" "installing $SPEC with pip"; fi
    replace_other_dist
    ensure_venv_links
    LAUNCHER="$BIN_DIR/$COMMAND"
    if [ "$DRY_RUN" = 0 ]; then
        if ! self_check "$LAUNCHER"; then
            say "self-check failed; reinstalling once with --force-reinstall"
            set -- "$bin/python" -m pip install --upgrade --force-reinstall --disable-pip-version-check "$SPEC"
            if [ "$WITH_TIKTOKEN" = 1 ]; then
                set -- "$@" tiktoken
            fi
            if run "$@"; then :; else status=$?; fail_install "$status" "reinstalling $SPEC with pip"; fi
            ensure_venv_links
            if ! self_check "$LAUNCHER"; then
                die "self-check failed after reinstalling $SPEC with $METHOD"
            fi
        fi
    fi
}

self_check() {
    launcher=$1
    [ "$DRY_RUN" = 0 ] || return 0
    if ! version=$("$launcher" --version 2>&1); then
        err "self-check failed: $launcher --version failed"
        return 1
    fi
    if [ -z "$version" ]; then
        err "self-check failed: $launcher --version printed nothing"
        return 1
    fi
    tmp=$(mktemp -d "${TMPDIR:-/tmp}/sneck-check-XXXXXX" 2>/dev/null) || {
        err "self-check failed: could not create a temporary folder"
        return 1
    }
    chmod 700 "$tmp" 2>/dev/null || true
    status=0
    doctor_out=$("$launcher" --data-dir "$tmp" doctor 2>&1) || status=$?
    ok=0
    if [ "$status" = 0 ]; then
        ok=1
    else
        case "$doctor_out" in
            *"issues found:"*"missing or unusable"*) [ "$status" = 1 ] && ok=1 ;;
        esac
    fi
    rm -rf "$tmp"
    if [ "$ok" = 0 ]; then
        err "self-check failed: $launcher --data-dir <temporary folder> doctor exited $status"
        return 1
    fi
    return 0
}

remove_owned_alias() {
    dir=$1
    alias="$dir/$SNECK"
    if [ -L "$alias" ] && [ "$(readlink "$alias" 2>/dev/null || true)" = "$COMMAND" ]; then
        run rm -f "$alias"
        removed=1
    fi
    return 0
}

remove_owned_links_under() {
    bin=$1
    root=$2
    for name in "$SNECK" "$COMMAND" "$LEGACY_COMMAND"; do
        path="$bin/$name"
        if [ -L "$path" ]; then
            target=$(readlink "$path" 2>/dev/null || true)
            if [ -n "$target" ] && path_under "$target" "$root"; then
                run rm -f "$path"
                removed=1
            fi
        fi
    done
    return 0
}

uninstall_uv() {
    uv_bin=$(uv_bin_dir 2>/dev/null || true)
    uv_tools=$(uv tool dir 2>/dev/null || true)
    for dist in "$NEW_DIST" "$OLD_DIST"; do
        if have uv && uv_holds "$dist"; then
            if run uv tool uninstall "$dist"; then :; else status=$?; fail_install "$status" "uv tool uninstall"; fi
            removed=1
        fi
    done
    if [ -n "$uv_bin" ]; then
        remove_owned_alias "$uv_bin"
        if [ -n "$uv_tools" ]; then
            remove_owned_links_under "$uv_bin" "$uv_tools/$NEW_DIST"
            remove_owned_links_under "$uv_bin" "$uv_tools/$OLD_DIST"
        fi
    fi
}

uninstall_pipx() {
    pipx_bin=$(pipx_bin_dir 2>/dev/null || true)
    pipx_venvs=$(pipx_local_venvs 2>/dev/null || true)
    for dist in "$NEW_DIST" "$OLD_DIST"; do
        if have pipx && pipx_holds "$dist"; then
            if run pipx uninstall "$dist"; then :; else status=$?; fail_install "$status" "pipx uninstall"; fi
            removed=1
        fi
    done
    if [ -n "$pipx_bin" ]; then
        remove_owned_alias "$pipx_bin"
        if [ -n "$pipx_venvs" ]; then
            remove_owned_links_under "$pipx_bin" "$pipx_venvs/$NEW_DIST"
            remove_owned_links_under "$pipx_bin" "$pipx_venvs/$OLD_DIST"
        fi
    fi
}

uninstall_venv() {
    if [ -e "$PREFIX" ] || [ -L "$PREFIX" ]; then
        if [ -d "$(dirname "$PREFIX")" ]; then
            lock_venv
        fi
    fi
    if [ ! -L "$PREFIX" ] && { marked_venv || legacy_venv; }; then
        if owned_launcher; then
            run rm -f "$link"
        fi
        remove_owned_links_under "$BIN_DIR" "$PREFIX"
        remove_owned_alias "$BIN_DIR"
        run rm -rf "$PREFIX"
        removed=1
    elif [ -e "$PREFIX" ] || [ -L "$PREFIX" ]; then
        say "leaving $PREFIX alone: ownership could not be verified"
        remove_owned_alias "$BIN_DIR"
    elif owned_launcher; then
        run rm -f "$link"
        remove_owned_alias "$BIN_DIR"
        removed=1
    else
        remove_owned_alias "$BIN_DIR"
        if [ -L "$link" ]; then
            say "leaving $link alone: it points to a different installation"
        fi
    fi
    if [ -L "$PYTHON_DIR" ]; then
        say "leaving $PYTHON_DIR alone: ownership could not be verified"
    elif [ -d "$PYTHON_DIR" ]; then
        if python_marked; then
            run rm -rf "$PYTHON_DIR"
            removed=1
        else
            say "leaving $PYTHON_DIR alone: ownership could not be verified"
        fi
    fi
    if [ "$DRY_RUN" = 0 ]; then
        parent=$(dirname "$PYTHON_DIR")
        cleanup_python_leftovers "$parent"
        cleanup_lock
        # Only the installer's own folder, never one chosen with --prefix.
        rmdir "$parent" 2>/dev/null || true
    fi
}

uninstall() {
    removed=0
    if [ "$METHOD" = "" ] || [ "$METHOD" = uv ]; then
        uninstall_uv
    fi
    if [ "$METHOD" = "" ] || [ "$METHOD" = pipx ]; then
        uninstall_pipx
    fi
    if [ "$METHOD" = "" ] || [ "$METHOD" = venv ]; then
        uninstall_venv
        # The other default folder, if an install of each name is present.
        other_app=$NEW_APP_DIR
        [ "$APP_DIR" != "$NEW_APP_DIR" ] || other_app=$OLD_APP_DIR
        if [ "$PREFIX" = "$DEFAULT_PREFIX" ] && { [ -e "$other_app" ] || [ -L "$other_app" ]; }; then
            PREFIX="$other_app/venv"
            PYTHON_DIR="$other_app/python"
            marker="$PREFIX/.skills-manager-install"
            uninstall_venv
        fi
    fi
    if [ "$removed" = 0 ]; then
        say "nothing installed by this script was found"
    else
        say "removed. Your skills and the manager's data directory were not touched."
    fi
}

command_is_ours() {
    name=$1
    expected=$2
    [ -n "$expected" ] || return 1
    found=$(command -v "$name" 2>/dev/null || true)
    [ -n "$found" ] || return 1
    same_path "$found" "$expected"
}

next_step_command() {
    if [ "$SNECK_AVAILABLE" = 1 ] && command_is_ours "$SNECK" "$SNECK_PATH"; then
        printf '%s webui' "$SNECK"
    elif command_is_ours "$COMMAND" "$LAUNCHER"; then
        printf '%s webui' "$COMMAND"
    else
        next_launcher=$LAUNCHER
        [ "$SNECK_AVAILABLE" != 1 ] || next_launcher=$SNECK_PATH
        printf '%s webui' "$(quote_sh "$next_launcher")"
    fi
}

verify() {
    if [ "$DRY_RUN" = 1 ]; then
        say "dry run: nothing was changed"
        return 0
    fi
    if ! version_text=$("$LAUNCHER" --version 2>&1); then
        die "$LAUNCHER failed its version check"
    fi
    say "installed: $version_text"
    found_sneck=$(command -v "$SNECK" 2>/dev/null || true)
    if [ -n "$found_sneck" ]; then
        if [ "$SNECK_AVAILABLE" != 1 ] || ! same_path "$found_sneck" "$SNECK_PATH"; then
            say "warning: sneck on your PATH is $found_sneck, another program; the terminal will run $found_sneck"
        fi
    fi
    folder=$(dirname "$SNECK_PATH")
    if ! path_has_dir "$folder"; then
        case "$METHOD" in
            uv) path_command="uv tool update-shell" ;;
            pipx) path_command="pipx ensurepath" ;;
            venv)
                case "${SHELL:-}" in
                    *fish)
                        path_command="fish_add_path $(quote_fish "$folder")" ;;
                    *)
                        path_command="export PATH=\"$(escape_double "$folder"):\$PATH\"" ;;
                esac ;;
        esac
        case "$path_command" in
            export*) say "to run sneck by name in this terminal, run the line below. To keep it, add the line to your shell's start-up file:" ;;
            *) say "to run sneck by name in new terminals, run:" ;;
        esac
        printf '%s\n' "$path_command"
    fi
    next=$(next_step_command)
    say "next step: run $next to open the local web app"
}

check_root() {
    if [ "$(id -u 2>/dev/null || echo 1)" = 0 ]; then
        if [ -n "${SUDO_USER:-}" ] && [ -n "${HOME:-}" ]; then
            # shellcheck disable=SC2012 # ls -ldn prints the numeric owner portably.
            owner=$(ls -ldn "$HOME" 2>/dev/null | { read -r _ _ owner _; printf '%s' "$owner"; })
            if [ -n "$owner" ] && [ "$owner" != 0 ]; then
                die "refusing to run under sudo: $HOME belongs to user id $owner, not root; run it again without sudo."
            fi
        fi
        if [ "$DRY_RUN" = 0 ]; then
            say "warning: running as root installs for root only; you probably want your own user"
        fi
    fi
}

main() {
    METHOD="${SKILLS_MGR_INSTALL_METHOD:-}"
    EXPLICIT_METHOD=0
    if [ -n "$METHOD" ]; then
        EXPLICIT_METHOD=1
    fi
    data_home="${XDG_DATA_HOME:-${HOME:?HOME is not set}/.local/share}"
    # Not "$data_home/sneck": that folder holds the manager's data.
    NEW_APP_DIR="$data_home/sneck-app"
    OLD_APP_DIR="$data_home/skill-control-plane"
    APP_DIR=$NEW_APP_DIR
    if [ ! -e "$NEW_APP_DIR" ] && [ -d "$OLD_APP_DIR" ]; then
        APP_DIR=$OLD_APP_DIR
    fi
    DEFAULT_PREFIX="$APP_DIR/venv"
    PREFIX="${SKILLS_MGR_INSTALL_PREFIX:-$DEFAULT_PREFIX}"
    BIN_DIR="${SKILLS_MGR_INSTALL_BIN_DIR:-${HOME:?HOME is not set}/.local/bin}"
    PYTHON_DIR="$APP_DIR/python"
    VERSION=""
    SPEC=""
    WITH_TIKTOKEN=0
    DRY_RUN=0
    UNINSTALL=0
    PYTHON=""
    LAUNCHER=""
    METHOD_BIN=""
    SNECK_PATH=""
    SNECK_AVAILABLE=1
    UV_TOOLS=""
    PIPX_VENVS=""

    while [ $# -gt 0 ]; do
        case "$1" in
            --method) [ $# -ge 2 ] || die "--method needs a value"; METHOD=$2; EXPLICIT_METHOD=1; shift 2 ;;
            --method=*) METHOD=${1#*=}; EXPLICIT_METHOD=1; shift ;;
            --version) [ $# -ge 2 ] || die "--version needs a value"; VERSION=$2; shift 2 ;;
            --version=*) VERSION=${1#*=}; shift ;;
            --source) SPEC="$SOURCE_ARCHIVE"; shift ;;
            --from) [ $# -ge 2 ] || die "--from needs a value"; SPEC=$2; shift 2 ;;
            --from=*) SPEC=${1#*=}; shift ;;
            --with-tiktoken) WITH_TIKTOKEN=1; shift ;;
            --prefix) [ $# -ge 2 ] || die "--prefix needs a value"; PREFIX=$2; shift 2 ;;
            --prefix=*) PREFIX=${1#*=}; shift ;;
            --bin-dir) [ $# -ge 2 ] || die "--bin-dir needs a value"; BIN_DIR=$2; shift 2 ;;
            --bin-dir=*) BIN_DIR=${1#*=}; shift ;;
            --dry-run) DRY_RUN=1; shift ;;
            --uninstall) UNINSTALL=1; shift ;;
            -h|--help) usage; exit 0 ;;
            *) die "unknown option: $1 (try --help)" ;;
        esac
    done

    case "$METHOD" in
        ''|uv|pipx|venv) ;;
        *) die "--method must be uv, pipx or venv, got '$METHOD'" ;;
    esac
    if [ -n "$VERSION" ]; then
        [ -z "$SPEC" ] || die "--version cannot be combined with --source or --from"
        case "$VERSION" in
            *[!0-9A-Za-z.+!-]*|-*) die "invalid --version '$VERSION'" ;;
        esac
        case "$VERSION" in
            0.*|1.0|1.0.*) DIST=$OLD_DIST; OTHER_DIST=$NEW_DIST ;;
        esac
        SPEC="$DIST==$VERSION"
    fi
    case "${SPEC##*/}" in
        skill_control_plane-*|skill-control-plane*) DIST=$OLD_DIST; OTHER_DIST=$NEW_DIST ;;
    esac
    [ -n "$SPEC" ] || SPEC="$DIST"
    case "$SPEC" in
        -*) die "a package spec cannot start with '-'" ;;
    esac
    case "$PREFIX" in /*) ;; *) PREFIX="$(pwd)/$PREFIX" ;; esac
    case "$BIN_DIR" in /*) ;; *) BIN_DIR="$(pwd)/$BIN_DIR" ;; esac
    while [ "$PREFIX" != "${PREFIX%/}" ]; do PREFIX=${PREFIX%/}; done
    case "$PREFIX" in ''|*/.|*/..) die "--prefix needs a virtual environment directory" ;; esac
    marker="$PREFIX/.skills-manager-install"
    link="$BIN_DIR/$COMMAND"

    check_root

    if [ "$UNINSTALL" = 1 ]; then
        uninstall
        return 0
    fi

    pick_method
    case "$METHOD" in
        uv)
            have uv || die "uv is not on PATH"
            METHOD_BIN=$(uv_bin_dir) || die "could not find uv's bin folder"
            UV_TOOLS=$(uv tool dir 2>/dev/null || true)
            SNECK_PATH="$METHOD_BIN/$SNECK"
            if conflict=$(uv_conflict "$METHOD_BIN" "$UV_TOOLS"); then
                if [ "$EXPLICIT_METHOD" = 1 ]; then
                    die "$conflict is another program, not Sneck's; uv --force would overwrite it. Remove it or choose --method venv."
                fi
                say "warning: $conflict is another program, not Sneck's; using the private virtual environment method so it is not replaced"
                METHOD=venv
                METHOD_BIN=""
                SNECK_PATH=""
                SNECK_AVAILABLE=1
            fi ;;
        pipx)
            have pipx || die "pipx is not on PATH"
            METHOD_BIN=$(pipx_bin_dir) || die "could not find pipx's bin folder"
            PIPX_VENVS=$(pipx_local_venvs 2>/dev/null || true)
            SNECK_PATH="$METHOD_BIN/$SNECK"
            if conflict=$(pipx_conflict "$METHOD_BIN" "$PIPX_VENVS"); then
                if [ "$EXPLICIT_METHOD" = 1 ]; then
                    die "$conflict is another program, not Sneck's; pipx --force would overwrite it. Remove it or choose --method venv."
                fi
                say "warning: $conflict is another program, not Sneck's; using the private virtual environment method so it is not replaced"
                METHOD=venv
                METHOD_BIN=""
                SNECK_PATH=""
                SNECK_AVAILABLE=1
            fi ;;
        venv)
            SNECK_PATH="$BIN_DIR/$SNECK" ;;
    esac
    if [ "$METHOD" = venv ]; then
        SNECK_PATH="$BIN_DIR/$SNECK"
    fi
    say "installing $SPEC with $METHOD"
    "install_$METHOD"
    verify
}

main "$@"
