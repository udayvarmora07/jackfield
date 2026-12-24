#!/bin/sh
# One-command installer for Sneck. PyPI package: sneck.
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
#   3. a private virtual environment plus a `sneck` link in ~/.local/bin, using a
#      Python >= 3.11 it finds. When no suitable Python is found it downloads a
#      private CPython from python-build-standalone (about 20-32 MB, SHA-256
#      checked) into ~/.local/share/sneck-app/python.
# An existing install is reused and upgraded. An install made by an earlier
# release is replaced, never left beside the new one.
#
# What it never does: run as root on purpose, edit your shell start-up files,
# download another installer (it may download Python itself), or touch your
# skills or the manager's data directory. Uninstall leaves that data in place.
#
# The whole script is a function called on the last line, so a download cut
# short cannot run half of it.

set -eu

# Where new folders are group-writable by default (umask 002, common on Ubuntu),
# this script, uv and pipx would create ~/.local/share that way, and Sneck
# refuses to keep its data there. A stricter umask is kept as it is.
umask g-w,o-w

# --- Names used by earlier releases --------------------------------------
# Upgrade and uninstall need them to find and remove those installs. No other
# part of this script spells them out.
OLD_DIST="skill-control-plane"          # package and app folder
OLD_DIST_INFO="skill_control_plane"     # its metadata folder
OLD_COMMAND="skills-mgr"                # commands that are no longer installed
OLDER_COMMAND="jackfield"
OLD_RECORD=".skills-manager-install"    # ownership record file
OLD_VENV_OWNER="skill-control-plane venv 1"
OLD_PYTHON_OWNER="skill-control-plane python 1"
OLD_LOCK_SUFFIX=".skills-manager-lock"
# -------------------------------------------------------------------------

DIST="sneck"
SNECK="sneck"
SOURCE_ARCHIVE="https://github.com/udayvarmora07/sneck/archive/refs/heads/main.tar.gz"
# Set to 1 once PyPI has our sneck. Before that anyone could register the name,
# so this script installs from GitHub and never asks PyPI for it.
ON_PYPI=0
# Ownership records written into the folders this script creates.
RECORD=".sneck-install"
VENV_OWNER="sneck venv 1"
PYTHON_OWNER="sneck python 1"
PYTHON_VERSION="3.13.18"
PYTHON_RELEASE="20261215"
PYTHON_BASE_URL="https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_RELEASE/cpython-$PYTHON_VERSION%2B$PYTHON_RELEASE"

usage() {
    cat <<'EOF'
Install Sneck in one step.

Usage: install.sh [options]

  --method M        uv, pipx or venv (default: reuse an existing install, else the first available)
  --version V       install this PyPI release (1.1.0 or later); refused until
                    sneck is on PyPI
  --source          install the current GitHub main branch (the default until
                    sneck is on PyPI)
  --from SPEC       install from any pip spec: a local checkout, a URL, a wheel
  --with-tiktoken   also install tiktoken for exact token counts
                    (it downloads one encoding file the first time it is used)
  --prefix DIR      venv method: where the environment lives
                    (default: $XDG_DATA_HOME/sneck-app/venv)
  --bin-dir DIR     venv method: where the sneck link goes
                    (default: ~/.local/bin)
  --dry-run         print the commands and the Python download step, change nothing
  --uninstall       remove what this script installed (your skills stay)
  -h, --help        show this help

The venv method downloads a private Python 3.13 (about 20-32 MB) when no
Python 3.11 or newer with venv and pip is available.

Environment: SNECK_INSTALL_METHOD, SNECK_INSTALL_PREFIX and
SNECK_INSTALL_BIN_DIR set the same defaults as the options above.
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

# $1 is a folder, $2 the record written now, $3 the record of earlier releases.
has_record() {
    file_matches "$1/$RECORD" "$2" || file_matches "$1/$OLD_RECORD" "$3"
}

python_marked() {
    has_record "${1:-$PYTHON_DIR}" "$PYTHON_OWNER" "$OLD_PYTHON_OWNER"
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
        */.python.sneck-old.*) python_marked "$1" ;;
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
        venv) pv_dir=$BIN_DIR ;;
        uv|pipx) pv_dir=${METHOD_BIN:-} ;;
        *) return 1 ;;
    esac
    [ -n "$pv_dir" ] || return 1
    for pv_name in "$SNECK" "$OLD_COMMAND"; do
        if [ -x "$pv_dir/$pv_name" ] && "$pv_dir/$pv_name" --version >/dev/null 2>&1; then
            return 0
        fi
    done
    return 1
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
    (umask 077; printf '%s\n' "$PYTHON_OWNER" > "$extracted/$RECORD") || {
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
    if [ "$OLD_OWNED" = 1 ] ||
        { [ ! -L "$PREFIX" ] && { marked_venv "$PREFIX" || legacy_venv "$PREFIX"; }; }; then
        METHOD=venv
    elif have uv && { uv_holds "$DIST" || uv_holds "$OLD_DIST"; }; then
        METHOD=uv
    elif have pipx && { pipx_holds "$DIST" || pipx_holds "$OLD_DIST"; }; then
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

# Is $1 a link to the command $3 inside the environment $2?
link_into() {
    [ -L "$1" ] || return 1
    li_target=$(readlink "$1") || return 1
    case "$li_target" in
        "$2/bin/$3"|"$2/Scripts/$3") return 0 ;;
    esac
    return 1
}

# A link into the chosen environment, or into the earlier one that is ours.
ours_venv_link() {
    link_into "$1" "$PREFIX" "$2" || { [ "$OLD_OWNED" = 1 ] && link_into "$1" "$OLD_PREFIX" "$2"; }
}

# Is $1 the relative `sneck` link that an earlier installer made?
is_old_alias() {
    [ -L "$1" ] && [ "$(readlink "$1" 2>/dev/null || true)" = "$OLD_COMMAND" ]
}

venv_sneck_ours() {
    vs_path="$BIN_DIR/$SNECK"
    if ours_venv_link "$vs_path" "$SNECK"; then return 0; fi
    is_old_alias "$vs_path" || return 1
    [ ! -e "$BIN_DIR/$OLD_COMMAND" ] || ours_venv_link "$BIN_DIR/$OLD_COMMAND" "$OLD_COMMAND"
}

venv_config() {
    vc_root=${1:-$PREFIX}
    [ ! -L "$vc_root/pyvenv.cfg" ] && [ -f "$vc_root/pyvenv.cfg" ]
}

marked_venv() {
    has_record "$1" "$VENV_OWNER" "$OLD_VENV_OWNER"
}

# Early installers left no ownership record, only the link to their command.
legacy_venv() {
    venv_config "$1" && link_into "$BIN_DIR/$OLD_COMMAND" "$1" "$OLD_COMMAND" || return 1
    lv_target=$(readlink "$BIN_DIR/$OLD_COMMAND") || return 1
    [ ! -L "$lv_target" ] && [ -f "$lv_target" ] && [ -x "$lv_target" ] || return 1
    [ "$1" = "$DEFAULT_PREFIX" ] || [ "$1" = "$OLD_PREFIX" ] || holds_only_sneck "$1"
}

# Without a record, outside the default folders, only an environment that holds
# Sneck and nothing but its own dependencies counts as ours, so a project's own
# environment is never rebuilt or removed.
holds_only_sneck() {
    hs_found=1
    for hs_info in "$1"/lib*/python*/site-packages/*.dist-info; do
        [ -d "$hs_info" ] || continue
        hs_name=${hs_info##*/}
        case "$hs_name" in
            "$OLD_DIST_INFO"-*|sneck-*)
                case "$hs_name" in
                    sneck-*) hs_dist=$DIST ;;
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
    cv_path="$BIN_DIR/$SNECK"
    if [ -L "$cv_path" ]; then
        venv_sneck_ours || die "$cv_path points to a different installation; pass --bin-dir"
    elif [ -e "$cv_path" ]; then
        die "$cv_path exists and is not a link; remove it or pass --bin-dir"
    fi
}

write_record() {
    if [ ! -e "$1/$RECORD" ] && [ ! -L "$1/$RECORD" ]; then
        (umask 077; set -C; printf '%s\n' "$2" > "$1/$RECORD")
    fi
}

# Once an install works, its folder carries only the current record.
rename_record() {
    [ "$DRY_RUN" = 0 ] && [ ! -L "$1" ] || return 0
    file_matches "$1/$OLD_RECORD" "$3" || return 0
    write_record "$1" "$2"
    rm -f "$1/$OLD_RECORD"
}

mark_venv() {
    say "recording virtual environment ownership in $PREFIX/$RECORD"
    if [ "$DRY_RUN" = 0 ]; then
        write_record "$PREFIX" "$VENV_OWNER"
    fi
}

# Empties environment $1 but keeps its ownership records, so an interrupted run
# can still tell that the folder is ours.
clear_venv() {
    for entry in "$1"/* "$1"/.[!.]* "$1"/..?*; do
        [ -e "$entry" ] || [ -L "$entry" ] || continue
        [ "$entry" = "$1/$RECORD" ] && continue
        [ "$entry" = "$1/$OLD_RECORD" ] && continue
        run rm -rf "$entry" || return 1
    done
}

cleanup_lock() {
    if [ -n "${lock_dir:-}" ] && [ -d "$lock_dir" ]; then
        rm -f "$lock_dir/pid" 2>/dev/null || true
        rmdir "$lock_dir" 2>/dev/null || true
    fi
}

# An earlier installer may still be working on environment $1.
check_old_lock() {
    [ "$DRY_RUN" = 0 ] || return 0
    co_dir="$1$OLD_LOCK_SUFFIX"
    [ -e "$co_dir" ] || [ -L "$co_dir" ] || return 0
    co_pid=""
    if [ -d "$co_dir" ] && [ ! -L "$co_dir" ] && [ ! -L "$co_dir/pid" ] && [ -f "$co_dir/pid" ]; then
        co_pid=$(cat "$co_dir/pid" 2>/dev/null || true)
    fi
    case "$co_pid" in
        ''|*[!0-9]*) ;;
        *)
            if ! kill -0 "$co_pid" 2>/dev/null; then
                rm -f "$co_dir/pid"
                rmdir "$co_dir" 2>/dev/null || true
                return 0
            fi ;;
    esac
    die "could not lock $1; check for another installer using this directory. If none is running, remove the lock folder $(quote_sh "$co_dir")"
}

lock_venv() {
    [ "$DRY_RUN" = 0 ] || return 0
    check_old_lock "$1"
    lock_dir="$1.sneck-lock"
    if mkdir "$lock_dir" 2>/dev/null; then
        printf '%s\n' "$$" > "$lock_dir/pid"
        trap 'cleanup_lock' EXIT
        trap 'exit 1' HUP INT TERM
        return 0
    fi
    if [ ! -d "$lock_dir" ] || [ -L "$lock_dir" ]; then
        die "could not lock $1; $lock_dir is not a lock folder"
    fi
    pid_file="$lock_dir/pid"
    if [ -L "$pid_file" ] || [ ! -f "$pid_file" ]; then
        die "could not lock $1; check for another installer using this directory. If none is running, remove the empty lock folder with: rmdir $(quote_sh "$lock_dir")"
    fi
    pid=$(cat "$pid_file" 2>/dev/null || true)
    case "$pid" in
        ''|*[!0-9]*)
            die "could not lock $1; check for another installer using this directory. If none is running, remove the lock folder with: rmdir $(quote_sh "$lock_dir")" ;;
    esac
    if kill -0 "$pid" 2>/dev/null; then
        die "could not lock $1; another installer (pid $pid) is using this directory"
    fi
    stale="$lock_dir.stale.$$"
    if ! mv "$lock_dir" "$stale" 2>/dev/null; then
        die "could not lock $1; another installer took over the lock"
    fi
    moved_pid=$(cat "$stale/pid" 2>/dev/null || true)
    if [ "$moved_pid" != "$pid" ]; then
        mv "$stale" "$lock_dir" 2>/dev/null || true
        die "could not lock $1; another installer is using this directory"
    fi
    rm -rf "$stale"
    if mkdir "$lock_dir" 2>/dev/null; then
        printf '%s\n' "$$" > "$lock_dir/pid"
        trap 'cleanup_lock' EXIT
        trap 'exit 1' HUP INT TERM
        return 0
    fi
    die "could not lock $1; another installer is using this directory"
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

# Is $1 a link into one of this package's tool folders below $2?
link_under_tools() {
    [ -L "$1" ] || return 1
    lt_target=$(readlink "$1" 2>/dev/null || true)
    [ -n "$lt_target" ] || return 1
    path_under "$lt_target" "$2/$DIST" || path_under "$lt_target" "$2/$OLD_DIST"
}

# $1 is the bin folder, $2 the tools folder, $3 the command name.
is_ours_tool_path() {
    if [ "$3" = "$SNECK" ] && is_old_alias "$1/$3"; then
        [ ! -e "$1/$OLD_COMMAND" ] || link_under_tools "$1/$OLD_COMMAND" "$2"
        return
    fi
    link_under_tools "$1/$3" "$2"
}

# Prints the first program that installing would overwrite or remove. $3 tells
# whether a package is installed: the old commands are only at risk when one is.
tool_conflict() {
    tc_bin=$1
    tc_tools=$2
    tc_holds=$3
    set -- "$SNECK"
    if "$tc_holds" "$DIST" || "$tc_holds" "$OLD_DIST"; then
        set -- "$SNECK" "$OLD_COMMAND" "$OLDER_COMMAND"
    fi
    for tc_name in "$@"; do
        if [ -e "$tc_bin/$tc_name" ] || [ -L "$tc_bin/$tc_name" ]; then
            if ! is_ours_tool_path "$tc_bin" "$tc_tools" "$tc_name"; then
                printf '%s' "$tc_bin/$tc_name"
                return 0
            fi
        fi
    done
    return 1
}

# An earlier installer's `sneck` link becomes a link to the real command.
replace_old_alias() {
    if [ "$DRY_RUN" = 0 ] && is_old_alias "$1/$SNECK" && [ -x "$2" ]; then
        run rm -f "$1/$SNECK"
        run ln -s "$2" "$1/$SNECK"
    fi
}

# Removes the named links in bin folder $1 that point below $2.
remove_links_under() {
    rl_bin=$1
    rl_root=$2
    shift 2
    for rl_name in "$@"; do
        rl_path="$rl_bin/$rl_name"
        if [ -L "$rl_path" ]; then
            rl_target=$(readlink "$rl_path" 2>/dev/null || true)
            if [ -n "$rl_target" ] && path_under "$rl_target" "$rl_root"; then
                run rm -f "$rl_path"
                removed=1
            fi
        fi
    done
    return 0
}

remove_old_tool_commands() {
    remove_links_under "$1" "$2/$DIST" "$OLD_COMMAND" "$OLDER_COMMAND"
    remove_links_under "$1" "$2/$OLD_DIST" "$OLD_COMMAND" "$OLDER_COMMAND"
}

check_tool_launcher() {
    [ "$DRY_RUN" = 0 ] || return 0
    # A link left by an earlier installer is not the new command.
    if is_old_alias "$LAUNCHER" || [ ! -f "$LAUNCHER" ] || [ ! -x "$LAUNCHER" ]; then
        die "the package did not install a $SNECK command"
    fi
    self_check "$LAUNCHER" || die "self-check failed after installing $SPEC with $METHOD"
}

install_uv() {
    set -- uv tool install --force --python '>=3.11'
    if [ "$WITH_TIKTOKEN" = 1 ]; then
        set -- "$@" --with tiktoken
    fi
    set -- "$@" "$SPEC"
    had_old=0
    if uv_holds "$OLD_DIST"; then had_old=1; fi
    if run "$@"; then :; else status=$?; fail_install "$status" "uv tool install"; fi
    replace_old_alias "$METHOD_BIN" "$UV_TOOLS/$DIST/bin/$SNECK"
    check_tool_launcher
    if [ "$had_old" = 1 ] && { [ "$DRY_RUN" = 1 ] || uv_holds "$DIST"; }; then
        say "replacing the earlier install"
        if run uv tool uninstall "$OLD_DIST"; then :; else status=$?; fail_install "$status" "uv tool uninstall"; fi
        # Should the removal have taken the command with it, put it back.
        if [ "$DRY_RUN" = 0 ] && [ ! -x "$LAUNCHER" ]; then
            if run "$@"; then :; else status=$?; fail_install "$status" "uv tool install"; fi
            check_tool_launcher
        fi
    fi
    remove_old_tool_commands "$METHOD_BIN" "$UV_TOOLS"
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

install_pipx() {
    python=$(find_python) || python=""
    set -- pipx install --force
    if [ -n "$python" ]; then
        set -- "$@" --python "$python"
    fi
    set -- "$@" "$SPEC"
    had_old=0
    if pipx_holds "$OLD_DIST"; then had_old=1; fi
    if run "$@"; then :; else status=$?; fail_install "$status" "pipx install"; fi
    replace_old_alias "$METHOD_BIN" "$PIPX_VENVS/$DIST/bin/$SNECK"
    check_tool_launcher
    if [ "$had_old" = 1 ] && { [ "$DRY_RUN" = 1 ] || pipx_holds "$DIST"; }; then
        say "replacing the earlier install"
        if run pipx uninstall "$OLD_DIST"; then :; else status=$?; fail_install "$status" "pipx uninstall"; fi
        # Should the removal have taken the command with it, put it back.
        if [ "$DRY_RUN" = 0 ] && [ ! -x "$LAUNCHER" ]; then
            if run "$@"; then :; else status=$?; fail_install "$status" "pipx install"; fi
            check_tool_launcher
        fi
    fi
    if [ "$WITH_TIKTOKEN" = 1 ]; then
        if run pipx inject "$DIST" tiktoken; then :; else status=$?; fail_install "$status" "pipx inject"; fi
    fi
    remove_old_tool_commands "$METHOD_BIN" "$PIPX_VENVS"
}

# Does environment $2 (default: the chosen one) hold the package $1?
venv_has_dist() {
    vh_root=${2:-$PREFIX}
    for vh_info in "$vh_root"/lib*/python*/site-packages/"$1"-*.dist-info \
        "$vh_root"/Lib/site-packages/"$1"-*.dist-info; do
        [ -d "$vh_info" ] && return 0
    done
    return 1
}

create_venv() {
    if run "$PYTHON" -m venv "$PREFIX"; then :; else status=$?; fail_install "$status" "creating the virtual environment"; fi
}

venv_launcher_works() {
    [ "$DRY_RUN" = 0 ] || return 0
    vl_path="$(venv_bin)/$SNECK"
    [ -f "$vl_path" ] && [ -x "$vl_path" ] && self_check "$vl_path"
}

# Extra pip options may be passed.
pip_install() {
    set -- "$(venv_bin)/python" -m pip install --upgrade --disable-pip-version-check "$@" "$SPEC"
    if [ "$WITH_TIKTOKEN" = 1 ]; then
        set -- "$@" tiktoken
    fi
    if run "$@"; then :; else status=$?; fail_install "$status" "installing $SPEC with pip"; fi
}

# Keep one package in the environment. pip removes files by name, so check the
# new command again afterwards.
replace_old_dist() {
    venv_has_dist "$OLD_DIST_INFO" || return 0
    [ "$DRY_RUN" = 1 ] || venv_has_dist "$DIST" || return 0
    say "replacing the earlier install"
    if run "$(venv_bin)/python" -m pip uninstall -y --disable-pip-version-check "$OLD_DIST"; then :; else
        status=$?; fail_install "$status" "removing the earlier package with pip"
    fi
    if [ "$DRY_RUN" = 0 ] && ! venv_launcher_works; then
        pip_install --force-reinstall --no-deps
        venv_launcher_works || die "self-check failed after reinstalling $SPEC with $METHOD"
    fi
}

link_venv_command() {
    lc_target="$(venv_bin)/$SNECK"
    lc_path="$BIN_DIR/$SNECK"
    if [ -L "$lc_path" ] && [ "$(readlink "$lc_path" 2>/dev/null || true)" = "$lc_target" ]; then
        return 0
    fi
    if [ -e "$lc_path" ] || [ -L "$lc_path" ]; then
        venv_sneck_ours || die "$lc_path exists and is not Sneck's; remove it or pass --bin-dir"
        run rm -f "$lc_path"
    fi
    run mkdir -p "$BIN_DIR"
    run ln -s "$lc_target" "$lc_path"
}

remove_old_venv_commands() {
    for ro_name in "$OLD_COMMAND" "$OLDER_COMMAND"; do
        if ours_venv_link "$BIN_DIR/$ro_name" "$ro_name"; then
            run rm -f "$BIN_DIR/$ro_name"
        fi
    done
}

# Prints a link in another folder on PATH that still uses environment $1.
other_link_into() {
    rest=${PATH:-}
    while [ -n "$rest" ]; do
        case "$rest" in
            *:*) entry=${rest%%:*}; rest=${rest#*:} ;;
            *) entry=$rest; rest="" ;;
        esac
        [ -n "$entry" ] || continue
        if same_path "$entry/$SNECK" "$BIN_DIR/$SNECK"; then continue; fi
        for ol_name in "$SNECK" "$OLD_COMMAND" "$OLDER_COMMAND"; do
            if link_into "$entry/$ol_name" "$1" "$ol_name"; then
                printf '%s' "$entry/$ol_name"
                return 0
            fi
        done
    done
    return 1
}

# The new install works: remove what an earlier release left in its own app
# folder. Nothing without an ownership record (or its launcher) is removed, and
# a failure here only warns.
retire_old_app() {
    [ "$PREFIX" = "$DEFAULT_PREFIX" ] || return 0
    if [ -e "$OLD_PREFIX" ] || [ -L "$OLD_PREFIX" ]; then
        [ "$OLD_OWNED" = 1 ] && [ ! "$OLD_PREFIX" -ef "$PREFIX" ] || return 0
        if other=$(other_link_into "$OLD_PREFIX"); then
            say "keeping the earlier install in $OLD_PREFIX: $other still uses it. To move that command, run again with --bin-dir $(quote_sh "$(dirname "$other")")"
            return 0
        fi
        say "removing the earlier install in $OLD_PREFIX"
        if [ "$DRY_RUN" = 0 ]; then write_record "$OLD_PREFIX" "$VENV_OWNER"; fi
        if ! { clear_venv "$OLD_PREFIX" && run rm -rf "$OLD_PREFIX"; }; then
            say "warning: could not remove all of $OLD_PREFIX; remove it by hand"
            return 0
        fi
    fi
    old_python="$OLD_APP_DIR/python"
    if [ -d "$old_python" ] && [ ! -L "$old_python" ] && [ ! "$old_python" -ef "$PYTHON_DIR" ] &&
        python_marked "$old_python"; then
        # An environment built from that Python still needs it.
        if ! grep -qF "$OLD_APP_DIR/" "$PREFIX/pyvenv.cfg" 2>/dev/null; then
            run rm -rf "$old_python" || say "warning: could not remove $old_python; remove it by hand"
        fi
    fi
    if [ "$DRY_RUN" = 0 ] && [ -d "$OLD_APP_DIR" ]; then
        cleanup_python_leftovers "$OLD_APP_DIR"
        rmdir "$OLD_APP_DIR" 2>/dev/null || true
    fi
}

install_venv() {
    unset PYTHONHOME PYTHONPATH PIP_TARGET PIP_PREFIX PIP_ROOT
    export PIP_USER=0 PIP_NO_INPUT=1
    [ ! -L "$PREFIX" ] || die "$PREFIX is a link; choose a virtual environment directory"
    check_venv_links
    run mkdir -p "$(dirname "$PREFIX")"
    lock_venv "$PREFIX"
    if [ "$OLD_OWNED" = 1 ]; then
        check_old_lock "$OLD_PREFIX"
        # Moving to the new folder keeps the optional package the old one had.
        if venv_has_dist tiktoken "$OLD_PREFIX"; then WITH_TIKTOKEN=1; fi
    fi
    ensure_python
    if [ -L "$PREFIX" ]; then
        die "$PREFIX is a link; choose a virtual environment directory"
    elif [ -e "$PREFIX" ]; then
        if ! marked_venv "$PREFIX"; then
            if [ ! -d "$PREFIX" ] || ! venv_config; then
                die "$PREFIX exists and is not a virtual environment; refusing to touch it"
            fi
            legacy_venv "$PREFIX" || die "$PREFIX does not belong to Sneck; choose a different --prefix"
            mark_venv
        fi
        if [ "$DRY_RUN" = 0 ] && ! venv_healthy; then
            say "rebuilding the virtual environment in $PREFIX"
            clear_venv "$PREFIX" || die "could not clear $PREFIX"
            create_venv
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
    if [ "$SPEC" = "$SOURCE_ARCHIVE" ]; then
        # main keeps its version number between releases, so pip would keep an older copy.
        pip_install --force-reinstall
    else
        pip_install
    fi
    # The command is checked inside the environment before any link changes.
    if ! venv_launcher_works; then
        say "self-check failed; reinstalling once with --force-reinstall"
        pip_install --force-reinstall
        venv_launcher_works || die "self-check failed after reinstalling $SPEC with $METHOD"
    fi
    replace_old_dist
    link_venv_command
    remove_old_venv_commands
    rename_record "$PREFIX" "$VENV_OWNER" "$OLD_VENV_OWNER"
    rename_record "$PYTHON_DIR" "$PYTHON_OWNER" "$OLD_PYTHON_OWNER"
    retire_old_app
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

# Removes an earlier installer's `sneck` link once nothing else answers to it.
remove_old_alias() {
    if is_old_alias "$1/$SNECK" && [ ! -e "$1/$OLD_COMMAND" ]; then
        run rm -f "$1/$SNECK"
        removed=1
    fi
    return 0
}

uninstall_uv() {
    uv_bin=$(uv_bin_dir 2>/dev/null || true)
    uv_tools=$(uv tool dir 2>/dev/null || true)
    for dist in "$DIST" "$OLD_DIST"; do
        if have uv && uv_holds "$dist"; then
            if run uv tool uninstall "$dist"; then :; else status=$?; fail_install "$status" "uv tool uninstall"; fi
            removed=1
        fi
    done
    if [ -n "$uv_bin" ]; then
        if [ -n "$uv_tools" ]; then
            remove_links_under "$uv_bin" "$uv_tools/$DIST" "$SNECK" "$OLD_COMMAND" "$OLDER_COMMAND"
            remove_links_under "$uv_bin" "$uv_tools/$OLD_DIST" "$SNECK" "$OLD_COMMAND" "$OLDER_COMMAND"
        fi
        remove_old_alias "$uv_bin"
    fi
}

uninstall_pipx() {
    pipx_bin=$(pipx_bin_dir 2>/dev/null || true)
    pipx_venvs=$(pipx_local_venvs 2>/dev/null || true)
    for dist in "$DIST" "$OLD_DIST"; do
        if have pipx && pipx_holds "$dist"; then
            if run pipx uninstall "$dist"; then :; else status=$?; fail_install "$status" "pipx uninstall"; fi
            removed=1
        fi
    done
    if [ -n "$pipx_bin" ]; then
        if [ -n "$pipx_venvs" ]; then
            remove_links_under "$pipx_bin" "$pipx_venvs/$DIST" "$SNECK" "$OLD_COMMAND" "$OLDER_COMMAND"
            remove_links_under "$pipx_bin" "$pipx_venvs/$OLD_DIST" "$SNECK" "$OLD_COMMAND" "$OLDER_COMMAND"
        fi
        remove_old_alias "$pipx_bin"
    fi
}

remove_links_to_venv() {
    for rv_name in "$SNECK" "$OLD_COMMAND" "$OLDER_COMMAND"; do
        if link_into "$BIN_DIR/$rv_name" "$1" "$rv_name"; then
            run rm -f "$BIN_DIR/$rv_name"
            removed=1
        fi
    done
}

# $1 is the environment, $2 the private Python beside it.
uninstall_venv() {
    un_prefix=$1
    un_python=$2
    if [ -e "$un_prefix" ] || [ -L "$un_prefix" ]; then
        if [ -d "$(dirname "$un_prefix")" ]; then
            lock_venv "$un_prefix"
        fi
    fi
    if [ ! -L "$un_prefix" ] && { marked_venv "$un_prefix" || legacy_venv "$un_prefix"; }; then
        remove_links_to_venv "$un_prefix"
        run rm -rf "$un_prefix"
        removed=1
    elif [ -e "$un_prefix" ] || [ -L "$un_prefix" ]; then
        say "leaving $un_prefix alone: ownership could not be verified"
    else
        remove_links_to_venv "$un_prefix"
    fi
    remove_old_alias "$BIN_DIR"
    if [ -L "$un_python" ]; then
        say "leaving $un_python alone: ownership could not be verified"
    elif [ -d "$un_python" ]; then
        if python_marked "$un_python"; then
            run rm -rf "$un_python"
            removed=1
        else
            say "leaving $un_python alone: ownership could not be verified"
        fi
    fi
    if [ "$DRY_RUN" = 0 ]; then
        parent=$(dirname "$un_python")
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
        # The earlier app folder first, when the default location was asked for.
        if [ "$PREFIX" = "$DEFAULT_PREFIX" ] && { [ -e "$OLD_APP_DIR" ] || [ -L "$OLD_APP_DIR" ]; } &&
            [ ! "$OLD_APP_DIR" -ef "$APP_DIR" ]; then
            uninstall_venv "$OLD_PREFIX" "$OLD_APP_DIR/python"
        fi
        uninstall_venv "$PREFIX" "$PYTHON_DIR"
        if [ "$DRY_RUN" = 0 ] && [ -L "$BIN_DIR/$SNECK" ]; then
            say "leaving $BIN_DIR/$SNECK alone: it points to a different installation"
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
    if command_is_ours "$SNECK" "$LAUNCHER"; then
        printf '%s webui' "$SNECK"
    else
        printf '%s webui' "$(quote_sh "$LAUNCHER")"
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
    if [ -n "$found_sneck" ] && ! same_path "$found_sneck" "$LAUNCHER"; then
        say "warning: sneck on your PATH is $found_sneck, another program; the terminal will run $found_sneck"
    fi
    folder=$(dirname "$LAUNCHER")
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
    METHOD="${SNECK_INSTALL_METHOD:-}"
    EXPLICIT_METHOD=0
    if [ -n "$METHOD" ]; then
        EXPLICIT_METHOD=1
    fi
    data_home="${XDG_DATA_HOME:-${HOME:?HOME is not set}/.local/share}"
    # Not "$data_home/sneck": that folder holds the manager's data.
    APP_DIR="$data_home/sneck-app"
    OLD_APP_DIR="$data_home/$OLD_DIST"
    DEFAULT_PREFIX="$APP_DIR/venv"
    OLD_PREFIX="$OLD_APP_DIR/venv"
    PREFIX="${SNECK_INSTALL_PREFIX:-$DEFAULT_PREFIX}"
    BIN_DIR="${SNECK_INSTALL_BIN_DIR:-${HOME:?HOME is not set}/.local/bin}"
    PYTHON_DIR="$APP_DIR/python"
    OLD_OWNED=0
    VERSION=""
    SPEC=""
    WITH_TIKTOKEN=0
    DRY_RUN=0
    UNINSTALL=0
    PYTHON=""
    LAUNCHER=""
    METHOD_BIN=""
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
            0|0[!0-9]*|1|1.0|1.0[!0-9]*) die "versions before 1.1.0 cannot be installed with this script" ;;
        esac
        [ "$ON_PYPI" = 1 ] || die "sneck is not on PyPI yet, so --version has nothing to install; leave it out to install from GitHub"
        SPEC="$DIST==$VERSION"
    fi
    # A folder says its own package name; anything else is judged by its name.
    if [ -n "$SPEC" ] && [ ! -d "$SPEC" ]; then
        for spec_name in "$SPEC" "${SPEC##*/}"; do
            case "$spec_name" in
                "$OLD_DIST"*|"$OLD_DIST_INFO"*) die "versions before 1.1.0 cannot be installed with this script" ;;
            esac
        done
    fi
    if [ -z "$SPEC" ]; then
        if [ "$ON_PYPI" = 1 ]; then SPEC="$DIST"; else SPEC="$SOURCE_ARCHIVE"; fi
    fi
    case "$SPEC" in
        -*) die "a package spec cannot start with '-'" ;;
    esac
    case "$PREFIX" in /*) ;; *) PREFIX="$(pwd)/$PREFIX" ;; esac
    case "$BIN_DIR" in /*) ;; *) BIN_DIR="$(pwd)/$BIN_DIR" ;; esac
    while [ "$PREFIX" != "${PREFIX%/}" ]; do PREFIX=${PREFIX%/}; done
    case "$PREFIX" in ''|*/.|*/..) die "--prefix needs a virtual environment directory" ;; esac

    check_root

    if [ "$UNINSTALL" = 1 ]; then
        uninstall
        return 0
    fi

    if [ "$PREFIX" = "$DEFAULT_PREFIX" ] && [ ! -L "$OLD_PREFIX" ] &&
        { marked_venv "$OLD_PREFIX" || legacy_venv "$OLD_PREFIX"; }; then
        OLD_OWNED=1
    fi
    pick_method
    case "$METHOD" in
        uv)
            have uv || die "uv is not on PATH"
            METHOD_BIN=$(uv_bin_dir) || die "could not find uv's bin folder"
            UV_TOOLS=$(uv tool dir 2>/dev/null || true)
            if conflict=$(tool_conflict "$METHOD_BIN" "$UV_TOOLS" uv_holds); then
                if [ "$EXPLICIT_METHOD" = 1 ]; then
                    die "$conflict is another program, not Sneck's; uv --force would overwrite it. Remove it or choose --method venv."
                fi
                say "warning: $conflict is another program, not Sneck's; using the private virtual environment method so it is not replaced"
                METHOD=venv
            fi ;;
        pipx)
            have pipx || die "pipx is not on PATH"
            METHOD_BIN=$(pipx_bin_dir) || die "could not find pipx's bin folder"
            PIPX_VENVS=$(pipx_local_venvs 2>/dev/null || true)
            if conflict=$(tool_conflict "$METHOD_BIN" "$PIPX_VENVS" pipx_holds); then
                if [ "$EXPLICIT_METHOD" = 1 ]; then
                    die "$conflict is another program, not Sneck's; pipx --force would overwrite it. Remove it or choose --method venv."
                fi
                say "warning: $conflict is another program, not Sneck's; using the private virtual environment method so it is not replaced"
                METHOD=venv
            fi ;;
    esac
    if [ "$METHOD" = venv ]; then
        METHOD_BIN=""
        LAUNCHER="$BIN_DIR/$SNECK"
    else
        LAUNCHER="$METHOD_BIN/$SNECK"
    fi
    say "installing $SPEC with $METHOD"
    "install_$METHOD"
    verify
}

main "$@"
