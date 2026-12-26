#!/bin/bash
# Launch the dedicated FreeCAD install with an isolated dev profile + the Operator Pane addon.
#
#   dev/launch.sh                 stock profile (clean FreeCAD defaults)
#   dev/launch.sh --skin          copy of your personal FreeCAD config (never written back)
#   dev/launch.sh --reset         delete the chosen dev profile first
#   dev/launch.sh --test NAME [--phase P] [--quit]   run tests/gui/NAME.py (or a script path)
#   dev/launch.sh --suite [--skin]                   full test suite, results in dev/logs;
#                                                    exit status 1 if anything failed
#   dev/launch.sh --no-gsd        interactive launch without the GenSurf workbench
#   dev/launch.sh --theme light   use a profile started in FreeCAD's Light (or dark, classic) theme
#   dev/launch.sh --nxt           the Nxt add-on (dev/external/FreeCAD-Nxt) instead of Operator Pane
#   dev/launch.sh --open FILE     open this model
#
# Interactive launches also load GenSurf from "FreeCAD GSD/GenSurf" next to this project (FREECAD_GSD overrides);
# the test suite does not, to keep test runs independent of it.
#
# Your normal FreeCAD settings (~/Library/Preferences/FreeCAD, ~/Library/Application Support/
# FreeCAD) are never used or modified, except read once to seed the --skin profile.
set -euo pipefail

DEV="$(cd "$(dirname "$0")" && pwd)"
PROJECT="$(dirname "$DEV")"
APP="${FREECAD_APP:-/Applications/FreeCAD 26.3.app}"
FREECAD="$APP/Contents/MacOS/FreeCAD"
PY="$APP/Contents/Resources/bin/python"
ADDON="$PROJECT/addon/OperatorPane"
GSD="${FREECAD_GSD:-$(dirname "$PROJECT")/FreeCAD GSD/GenSurf}"
NXT="$DEV/external/FreeCAD-Nxt"
LOGS="$DEV/logs"
TEST_TIMEOUT="${OPERATOR_PANE_TEST_TIMEOUT:-240}"  # seconds before a hung test run is stopped

MODE=stock; RESET=0; TEST=""; PHASE=main; QUIT=0; SUITE=0; USE_GSD=1; USE_NXT=0; THEME=""; OPEN=()
while [ $# -gt 0 ]; do
    case "$1" in
        --skin) MODE=skin ;;
        --reset) RESET=1 ;;
        --test) TEST="$2"; shift ;;
        --phase) PHASE="$2"; shift ;;
        --quit) QUIT=1 ;;
        --suite) SUITE=1 ;;
        --no-gsd) USE_GSD=0 ;;
        --nxt) USE_NXT=1; MODE=nxt ;;
        --open) OPEN=("$2"); shift ;;
        --theme) THEME="$2"; MODE="theme-$2"; shift ;;
        -h|--help) awk 'NR > 1 { if (!/^#/) exit; print }' "$0"; exit 0 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

[ -x "$FREECAD" ] || { echo "FreeCAD not found: $FREECAD (set FREECAD_APP)" >&2; exit 1; }
PROFILE="$DEV/profiles/$MODE"
TEMP="${TMPDIR:-/tmp}/freecad-operator-pane-$MODE"
OURS=(-M "$ADDON"); [ "$USE_NXT" = 1 ] && OURS=()

seed_skin_profile() {
    local cfg data
    cfg="$(ls "$HOME"/Library/Preferences/FreeCAD/v*-*/user.cfg 2>/dev/null \
           | sort -V | tail -1 || true)"  # the newest version's
    if [ -z "$cfg" ]; then
        echo "warning: no personal user.cfg found under ~/Library/Preferences/FreeCAD" >&2
        return
    fi
    cp "$cfg" "$PROFILE/user.cfg"
    data="$HOME/Library/Application Support/FreeCAD/$(basename "$(dirname "$cfg")")"
    [ -d "$data/Gui" ] && cp -R "$data/Gui" "$PROFILE/Gui"
    echo "skin profile seeded from $cfg"
}

seed_theme_profile() {  # FreeCAD's own theme pack, read from the bundle (never modified)
    local name
    case "$THEME" in
        light) name="FreeCAD Light" ;; dark) name="FreeCAD Dark" ;; classic) name="FreeCAD Classic" ;;
        *) echo "unknown theme: $THEME (light, dark or classic)" >&2; exit 2 ;;
    esac
    cp "$APP/Contents/Resources/share/Gui/PreferencePacks/$name/$name.cfg" "$PROFILE/user.cfg"
}

prepare_profile() {
    [ "$RESET" = 1 ] && rm -rf "$PROFILE"
    if [ ! -d "$PROFILE" ]; then
        mkdir -p "$PROFILE"
        [ "$MODE" = skin ] && seed_skin_profile
        [ -n "$THEME" ] && seed_theme_profile
    fi
    if [ "$USE_NXT" = 1 ]; then  # installed in this profile only, as the Addon Manager would
        [ -f "$NXT/package.xml" ] || { echo "Nxt not found: $NXT" >&2; exit 1; }
        mkdir -p "$PROFILE/Mod"
        [ -e "$PROFILE/Mod/FreeCAD-Nxt" ] || ln -s "$NXT" "$PROFILE/Mod/FreeCAD-Nxt"
    fi
    mkdir -p "$TEMP" "$LOGS"
}

run_freecad() {  # extra args are passed to FreeCAD
    FREECAD_USER_HOME="$PROFILE" FREECAD_USER_TEMP="$TEMP" \
    PYTHONPYCACHEPREFIX="$TEMP/pycache" OPERATOR_PANE_LOG_DIR="$LOGS" \
        "$FREECAD" ${OURS[@]+"${OURS[@]}"} "$@"
}

kill_tree() {  # pid: stop a process and its descendants
    local child
    for child in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$child"; done
    kill "$1" 2>/dev/null || true
}

run_test() {  # name phase; returns 1 if the test failed, hung or left no results
    local pid waited=0 hung=0
    echo "== $1 / $2"
    OPERATOR_PANE_TEST_PHASE="$2" OPERATOR_PANE_TEST_QUIT=1 \
        run_freecad "$PROJECT/tests/gui/$1.py" > "$LOGS/freecad_$1_$2.log" 2>&1 &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
        sleep 1; waited=$((waited + 1))
        if [ "$waited" -ge "$TEST_TIMEOUT" ]; then
            hung=1; kill_tree "$pid"; break
        fi
    done
    wait "$pid" 2>/dev/null || true
    [ "$hung" = 1 ] && echo "  FreeCAD did not quit within ${TEST_TIMEOUT}s and was stopped"
    "$PY" - "$LOGS/$1_$2.json" "$hung" <<'PYEOF'
import json, sys
try:
    r = json.load(open(sys.argv[1]))
except Exception as exc:
    print("  no results:", exc); sys.exit(1)
print("  " + r["summary"])
failed = [c for c in r["checks"] if not c["ok"]]
for c in failed:
    print("  FAIL", c["name"], json.dumps(c["detail"])[:400])
sys.exit(1 if failed or not r["checks"] or sys.argv[2] == "1" else 0)
PYEOF
}

if [ "$SUITE" = 1 ]; then
    rm -rf "$LOGS"/*.json "$LOGS"/*.log "$LOGS"/*.png "$LOGS"/shots "$LOGS"/part_*.txt
    mkdir -p "$LOGS"
    # The tests run side by side, each with a profile and a temporary folder of its own.
    # The lifecycle phases follow one another: each starts from what the last one left.
    BASE_PROFILE="$PROFILE"; BASE_TEMP="$TEMP"; PIDS=()
    TESTS=(spike_lifecycle box_operator pad_operator partdesign_operators outside_changes)
    for name in "${TESTS[@]}"; do
        (
            PROFILE="$BASE_PROFILE-suite-$name"; TEMP="$BASE_TEMP-suite-$name"
            RESET=1; prepare_profile
            status=0; phases=main
            [ "$name" = spike_lifecycle ] && phases="main quit-in-lab after-quit"
            for phase in $phases; do run_test "$name" "$phase" || status=1; done
            exit "$status"
        ) > "$LOGS/part_$name.txt" 2>&1 &
        PIDS+=("$!")
    done
    STATUS=0
    for pid in "${PIDS[@]}"; do wait "$pid" || STATUS=1; done
    {
        for name in "${TESTS[@]}"; do cat "$LOGS/part_$name.txt"; rm -f "$LOGS/part_$name.txt"; done
        [ "$STATUS" = 0 ] && echo "SUITE PASSED" || echo "SUITE FAILED"
        exit "$STATUS"
    } | tee "$LOGS/summary.txt"
    exit "${PIPESTATUS[0]}"
fi

prepare_profile
EXTRA=()
if [ "$USE_GSD" = 1 ]; then
    if [ -f "$GSD/InitGui.py" ]; then EXTRA=(-M "$GSD"); else echo "warning: GSD not found at $GSD" >&2; fi
fi
if [ -n "$TEST" ]; then
    [ "$QUIT" = 1 ] && export OPERATOR_PANE_TEST_QUIT=1
    SCRIPT="$PROJECT/tests/gui/$TEST.py"
    case "$TEST" in */*) SCRIPT="$TEST" ;; esac  # a path, e.g. dev/compare_pad.py
    OPERATOR_PANE_TEST_PHASE="$PHASE" run_freecad ${EXTRA[@]+"${EXTRA[@]}"} "$SCRIPT"
else
    exec env FREECAD_USER_HOME="$PROFILE" FREECAD_USER_TEMP="$TEMP" \
        PYTHONPYCACHEPREFIX="$TEMP/pycache" OPERATOR_PANE_LOG_DIR="$LOGS" \
        "$FREECAD" ${OURS[@]+"${OURS[@]}"} ${EXTRA[@]+"${EXTRA[@]}"} ${OPEN[@]+"${OPEN[@]}"}
fi
