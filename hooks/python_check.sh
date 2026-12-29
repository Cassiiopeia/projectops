#!/bin/sh
# Session start: say what to install when no usable Python 3 is on this computer. Needs no Python itself.
# Prints nothing when all is well, and always exits 0 (a session is never blocked).
# Same rules and wording as hooks/python_check.ps1; the node side is src/core/python-check.js
home=${PROJECTOPS_HOME:-$HOME/.projectops}
# Off switch (a company computer, or the user does not want to hear it)
[ -f "$home/config/python-check.off" ] && exit 0
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." 2>/dev/null && pwd) || exit 0
minimum=
read -r minimum 2>/dev/null < "$root/src/core/python-minimum.txt"
carriage_return=$(printf '\r')
minimum=${minimum%"$carriage_return"}
case $minimum in [0-9]*.[0-9]*) ;; *) exit 0 ;; esac

# Only an interpreter that runs counts: python3 > python > py -3
newest_old_version=
has_store_stub=
for candidate in python3 python py; do
  interpreter_path=$(command -v "$candidate" 2>/dev/null) || continue
  # (not "path": zsh ties that name to PATH)
  # The macOS placeholder opens an "install developer tools" dialog when run without them
  if [ "$interpreter_path" = /usr/bin/python3 ] && [ "$(uname -s)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
  option=
  [ "$candidate" = py ] && option=-3
  if ! version=$("$interpreter_path" $option -E -c 'import sys;print("%d.%d"%sys.version_info[:2])' </dev/null 2>/dev/null); then
    case $interpreter_path in *WindowsApps*) has_store_stub=1 ;; esac
    continue
  fi
  version=${version%"$carriage_return"}
  case $version in [0-9]*.[0-9]*) ;; *) continue ;; esac
  major=${version%%.*}
  minor=${version#*.}
  if [ "$major" -gt "${minimum%%.*}" ] || { [ "$major" -eq "${minimum%%.*}" ] && [ "$minor" -ge "${minimum#*.}" ]; }; then
    # Fine: forget what was told, so a later breakage is told again
    [ -f "$home/work/python-check/told" ] && rm -f "$home/work/python-check/told"
    exit 0
  fi
  [ -z "$newest_old_version" ] && newest_old_version=$version
done

if [ -n "$newest_old_version" ]; then
  state="too_old $newest_old_version"
  found="only Python $newest_old_version"
elif [ -n "$has_store_stub" ]; then
  state=store_stub
  found="the Windows Store placeholder, which is not a real Python"
else
  state=missing
  found="no Python 3"
fi

# Once a day, and again as soon as the state changes
told="$(date +%Y-%m-%d) $state"
previous=
[ -f "$home/work/python-check/told" ] && read -r previous < "$home/work/python-check/told"
previous=${previous%"$carriage_return"}
[ "$previous" = "$told" ] && exit 0
mkdir -p "$home/work/python-check" 2>/dev/null && printf '%s\n' "$told" 2>/dev/null > "$home/work/python-check/told"

# One install command for this computer
command_line=
check_command="python3 --version"
case $(uname -s) in
  Darwin) command -v brew >/dev/null 2>&1 && command_line="brew install python" ;;
  MINGW* | MSYS* | CYGWIN*)
    check_command="python --version"
    command -v winget >/dev/null 2>&1 && command_line='winget install -e --id Python.Python.3.13 --override "/passive PrependPath=1"' ;;
  *)
    if command -v apt-get >/dev/null 2>&1; then command_line="sudo apt-get install -y python3"
    elif command -v dnf >/dev/null 2>&1; then command_line="sudo dnf install -y python3"
    elif command -v pacman >/dev/null 2>&1; then command_line="sudo pacman -S python"
    elif command -v zypper >/dev/null 2>&1; then command_line="sudo zypper install python3"
    elif command -v apk >/dev/null 2>&1; then command_line="sudo apk add python3"
    fi ;;
esac

echo "[projectops] Python $minimum or newer is needed: projectops skills (issues, commits, reports, reviews, app launching) cannot run on this computer yet. Found: $found."
if [ -n "$command_line" ]; then
  echo "Install: $command_line  (or download from https://www.python.org/downloads/)"
else
  echo "Install: download from https://www.python.org/downloads/ (on Windows, tick \"Add python.exe to PATH\")"
fi
echo "Tell the user this in their language. Ask first and run the command only after they agree; never install on your own. If it asks for an administrator password, the user types it. Afterwards check with \`$check_command\` (a new terminal or session may be needed)."
echo "To stop this notice, create the file $home/config/python-check.off"
exit 0
