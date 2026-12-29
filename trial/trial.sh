#!/bin/bash
# The trial before a release test is built: what a script can see and press of Colia on a Mac GitHub lends.
#
# Usage: scripts/release-trial/trial.sh <folder for the results>          on GitHub's Mac (workflow.yml beside this)
#        scripts/release-trial/trial.sh --here <folder for the results>   only what installs and starts nothing
#
# TRIAL_DMG (address) and TRIAL_SHA256 (its published sum) name the release. It answers questions, so a step that fails
# is written down and the next one runs; it ends red only when the package itself is wrong. The results: report.md (one
# line a question), log.txt and numbered pictures. Without --here it installs Colia for real, so it refuses any Mac but
# GitHub's own.
set -uo pipefail
. "$(dirname "$0")/../usage.sh" 2>/dev/null || true # the trial's own repository has only this folder

HERE=
if [ "${1:-}" = --here ]; then
    HERE=1
    shift
fi
[ $# = 1 ] || { echo "usage: trial.sh [--here] <folder for the results>" >&2; exit 64; }
if [ -z "$HERE" ] && { [ "${GITHUB_ACTIONS:-}" != true ] || [ "${RUNNER_ENVIRONMENT:-}" != github-hosted ]; }; then
    echo "trial: this installs Colia for real, so it runs only on a Mac GitHub lends; --here for what is safe on this one" >&2
    exit 64
fi
: "${TRIAL_DMG:?the address of the .dmg}" "${TRIAL_SHA256:?its published sum}"

mkdir -p "$1"
OUT=$(cd "$1" && pwd)
SOURCE=$(cd "$(dirname "$0")" && pwd)
WORK=$(mktemp -d "${TMPDIR:-/tmp}/colia-trial.XXXXXX")
MOUNT=$WORK/mount
cleanup() {
    [ ! -d "$MOUNT/Colia.app" ] || hdiutil detach "$MOUNT" -quiet || hdiutil detach "$MOUNT" -force -quiet
    rm -rf "$WORK"
}
trap cleanup EXIT
: >"$OUT/log.txt"
printf '| Question | Answer | At second |\n|---|---|---|\n' >"$OUT/report.md"

log() { printf '%s\n' "$*" | tee -a "$OUT/log.txt"; }
run() { # the command and all it says, into the log
    log "\$ $*"
    "$@" 2>&1 | tee -a "$OUT/log.txt"
    return "${PIPESTATUS[0]}"
}
answer() { # <question> <answer>
    printf '| %s | %s | %s |\n' "$1" "$(printf '%s' "$2" | tr '\n|' ' /')" "$SECONDS" >>"$OUT/report.md"
    log "== $1: $2"
}
wrong() {
    answer "$1" "WRONG: $2"
    exit 1
}
limit() { # <seconds> <command…>: ends a command that hangs
    local s=$1
    shift
    perl -e 'alarm shift; exec @ARGV or exit 127' "$s" "$@"
}
shot() { # <name>: the whole screen
    if limit 20 screencapture -x "$OUT/$1.png" 2>>"$OUT/log.txt" && [ -s "$OUT/$1.png" ]; then
        log "picture: $1.png $(sips -g pixelWidth -g pixelHeight "$OUT/$1.png" | awk '/pixel/{printf "%s ", $2}')"
    else
        log "picture: $1.png was NOT made"
        return 1
    fi
}

# 1. The machine, and whether anybody was here before.
answer "Which Mac" "$(uname -m), macOS $(sw_vers -productVersion), $(sysctl -n hw.ncpu) cores, $(($(sysctl -n hw.memsize) / 1073741824)) GB"
if [ -z "$HERE" ]; then
    # Two jobs that shared a machine would find each other's mark, or show one start time and one machine number.
    mark=$HOME/colia-trial-was-here
    if [ -e "$mark" ]; then seen="NO: an earlier run's mark is here"; else seen="no mark of an earlier run"; fi
    touch "$mark"
    machine=$(ioreg -rd1 -c IOPlatformExpertDevice | awk -F'"' '/IOPlatformUUID/{print $4}' | shasum | cut -c1-10)
    answer "Is it a new machine" "$seen; machine $machine, start $(sysctl -n kern.bootsessionuuid | cut -c1-8), up since $(sysctl -n kern.boottime | sed 's/.*} //')"
    traces=
    for p in "$HOME/.colia" /Applications/Colia.app "$HOME/Library/LaunchAgents/"*colia*; do [ ! -e "$p" ] || traces="$traces $p"; done
    answer "Anything of Colia before" "${traces:-nothing}"
    answer "Claude Code there" "$(command -v claude || echo no)"
fi
answer "Whose screen" "$(launchctl managername) session, at the screen: $(stat -f %Su /dev/console), we are $(id -un)"
answer "Gatekeeper, SIP" "$(spctl --status 2>&1); $(csrutil status 2>&1)"

# 2. The screen, and what this script may do on it.
if run xcrun swiftc -swift-version 5 -suppress-warnings -o "$WORK/probe" "$SOURCE/probe.swift"; then
    answer "The screen and the permissions" "$("$WORK/probe" screen 2>&1 | paste -sd ';' -)"
else
    answer "The screen and the permissions" "the probe did not compile (log.txt)"
fi
probe() { limit 60 "$WORK/probe" "$@"; }
if [ -z "$HERE" ]; then
    if shot 01-desktop; then answer "Does screencapture work" "a file came; look at 01-desktop.png"; else answer "Does screencapture work" no; fi
fi

# 3. The package, as a stranger downloads it.
DMG=$WORK/Colia.dmg
run curl -fsSL --retry 3 --max-time 300 -o "$DMG" "$TRIAL_DMG" || wrong "The download" "it did not come"
sum=$(shasum -a 256 "$DMG" | cut -d' ' -f1)
[ "$sum" = "$TRIAL_SHA256" ] || wrong "The published sum" "the file is $sum, published is $TRIAL_SHA256"
answer "The published sum" "the same, $(du -h "$DMG" | cut -f1 | tr -d ' ')"
# curl leaves no mark; a browser does, and without it Gatekeeper is never asked.
xattr -w com.apple.quarantine "0081;$(printf %x "$(date +%s)");Safari;$(uuidgen)" "$DMG"
mkdir "$MOUNT"
run hdiutil attach -readonly -nobrowse -noautoopen -mountpoint "$MOUNT" "$DMG" || wrong "The disk image" "it does not open"
[ -d "$MOUNT/Colia.app" ] && [ "$(readlink "$MOUNT/Applications")" = /Applications ] ||
    wrong "The disk image" "Colia.app or the way to Applications is missing"
for exe in ColiaApp colia coliad; do
    [ -x "$MOUNT/Colia.app/Contents/MacOS/$exe" ] || wrong "The app's parts" "$exe is missing"
done
run codesign --verify --deep --strict "$MOUNT/Colia.app" || wrong "The seal" "the app is not what was signed"
answer "The package" "opens; its parts are there and match the seal"
answer "The signature" "$(codesign -dv "$MOUNT/Colia.app" 2>&1 | grep -E '^(Signature|TeamIdentifier)' | paste -sd ';' -)"
answer "Gatekeeper's word on it" "$(spctl --assess --type execute -vv "$MOUNT/Colia.app" 2>&1 | sed "s|$MOUNT/||" | paste -sd ';' -)"
if [ -n "$HERE" ]; then
    answer "The whole time" "$SECONDS s; nothing was installed or started"
    exit 0
fi

# 4. Installed and opened as a stranger does: Gatekeeper first.
APP=/Applications/Colia.app
run ditto "$MOUNT/Colia.app" "$APP" || wrong "The copy to Applications" "it failed"
xattr -p com.apple.quarantine "$APP" >/dev/null 2>&1 ||
    xattr -w com.apple.quarantine "$(xattr -p com.apple.quarantine "$DMG")" "$APP"
log "the mark of a download on the app: $(xattr -p com.apple.quarantine "$APP")"
app_pid() { pgrep -f "$APP/Contents/MacOS/ColiaApp" | head -1; }
limit 150 open "$APP" >>"$OUT/log.txt" 2>&1 &
# Gatekeeper reads the whole app first: 10 s on Apple silicon, over a minute on Intel.
asked=$SECONDS
agent=
warning() { [ -n "$agent" ] && [ -n "$("$WORK/probe" windows "$agent")" ]; }
until warning || [ -n "$(app_pid)" ] || [ $((SECONDS - asked)) -ge 120 ]; do
    sleep 1
    agent=$(pgrep -x CoreServicesUIAgent | head -1)
done
came=$((SECONDS - asked))
sleep 2
shot 02-gatekeeper
run probe windows
if warning; then
    run probe tree "$agent"
    answer "Does Gatekeeper stop it" "yes, its warning came after $came s; 02-gatekeeper.png"
else
    answer "Does Gatekeeper stop it" "NO warning in $came s (Colia's process: $(app_pid)); 02-gatekeeper.png"
fi
# The warning is answered as a person answers it: while it stands, macOS opens Colia no second time (error -10673).
if warning; then
    said=$(probe click "$agent" Done 2>&1)
    log "$said"
    for _ in $(seq 1 20); do
        warning || break
        sleep 0.5
    done
    if warning; then
        answer "Can the warning be answered" "NO: it still stands; $said"
    else
        answer "Can the warning be answered" "yes, it went after a mouse click on Done ($said)"
    fi
fi
wait # the first opening ends with its answer
# "Open Anyway" in System Settings asks for a password; taking the mark away stands in for it.
xattr -dr com.apple.quarantine "$APP"
sleep 2

# 5. The first start.
started=$SECONDS
run limit 90 open "$APP"
PID=
window=
for _ in $(seq 1 180); do
    PID=$(app_pid)
    [ -z "$PID" ] || window=$("$WORK/probe" windows "$PID" | awk -F'\t' '$4 == "layer 0"' | head -1)
    [ -z "$window" ] || break
    sleep 0.5
done
if [ -n "$window" ]; then
    answer "Does the window come up" "yes, after $((SECONDS - started)) s: $(printf '%s' "$window" | cut -f3)"
else
    answer "Does the window come up" "NO window in $((SECONDS - started)) s (process: ${PID:-none})"
fi
sleep 5
shot 03-first-start
id=$(printf '%s' "$window" | sed -n 's/.*window //p')
[ -z "$id" ] || run limit 20 screencapture -x -o -l "$id" "$OUT/04-window-alone.png"

# 6. Can it be read and pressed: accessibility, the mouse, the keyboard. The button opens a sheet; Escape closes it.
BUTTON=${TRIAL_BUTTON:-New Project…}
words() { probe tree "$PID" 2>&1 | grep -o '“.*”' | sort -u; }
if [ -n "$PID" ] && probe tree "$PID" >"$OUT/window-words.txt" 2>&1; then
    answer "Can the window be read" "yes, $(wc -l <"$OUT/window-words.txt" | tr -d ' ') elements, $(grep -c AXButton "$OUT/window-words.txt") buttons (window-words.txt)"
else
    answer "Can the window be read" "no: $(tail -1 "$OUT/window-words.txt" 2>/dev/null)"
fi
answer "The same through System Events" "$(limit 20 osascript -e 'tell application "System Events" to tell process "ColiaApp" to get {name, size} of windows' 2>&1 | tail -1)"
try() { # <question> <picture> <probe's words…>: did the window's words change
    local question=$1 picture=$2 before after said
    shift 2
    before=$(words)
    said=$(probe "$@" 2>&1)
    log "$said"
    sleep 2
    shot "$picture"
    after=$(words)
    if [ -n "$after" ] && [ "$before" != "$after" ]; then
        answer "$question" "yes, the window changed; $picture.png"
        diff <(printf '%s\n' "$before") <(printf '%s\n' "$after") | head -20 >>"$OUT/log.txt"
    else
        answer "$question" "NO change; ${said:-the probe said nothing}"
    fi
}
if [ -n "$PID" ]; then
    try "Can a button be pressed (accessibility)" 05-pressed press "$PID" "$BUTTON"
    try "Can a key be pressed" 06-escape key 53
    try "Can the mouse click" 07-clicked click "$PID" "$BUTTON"
    probe key 53
fi

# 7. The other road: the app pictures itself, needing no permission. A release has had this since 25 December 2026, so
# preview.2 cannot: without a picture the app is ended after 25 s.
env COLIA_SNAPSHOT="$OUT/08-own-picture.png" COLIA_HOME="$WORK/other-home" COLIA_HOOK_PORT=59997 \
    perl -e 'alarm shift; exec @ARGV' 25 "$APP/Contents/MacOS/ColiaApp" -ApplePersistenceIgnoreState YES >>"$OUT/log.txt" 2>&1
if [ -s "$OUT/08-own-picture.png" ]; then answer "Does COLIA_SNAPSHOT work" "yes, 08-own-picture.png"; else answer "Does COLIA_SNAPSHOT work" "NO picture (preview.2 was built before a release could)"; fi

# 8. The helper and the phone page, in WebKit.
colia=$APP/Contents/MacOS/colia
run limit 60 "$colia" daemon install
for _ in $(seq 1 40); do
    [ ! -S "$HOME/.colia/coliad.sock" ] || break
    sleep 0.5
done
if [ -S "$HOME/.colia/coliad.sock" ]; then answer "Does the helper start" yes; else answer "Does the helper start" "NO (log.txt)"; fi
run limit 60 "$colia" web on
code=$(limit 30 "$colia" contract intent '{"phonePair": {}}' 2>>"$OUT/log.txt" |
    python3 -c 'import json, sys; d = json.load(sys.stdin); print((d.get("accepted") or d)["secret"])' 2>>"$OUT/log.txt")
pair='[...document.querySelectorAll("button")].find(b => b.textContent.trim() === "Pair").click(); "paired"'
page=$(probe web "http://127.0.0.1:7719/#pair=$code" "$pair" "$OUT/09-phone-page.png" 2>&1)
log "${page//$code/…}"
if [ -s "$OUT/09-phone-page.png" ]; then
    answer "Does WebKit draw the phone page" "a picture came, 09-phone-page.png; the page says: $(printf '%s' "$page" | sed -n '/^page says: /,$p' | tr -s '\n' ' ' | cut -c11-150)"
else
    answer "Does WebKit draw the phone page" NO
fi
shot 10-end
answer "The whole time" "$SECONDS s"
