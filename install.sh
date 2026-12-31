#!/bin/sh
# Spark OS installer for macOS and Linux. It never asks for sudo and changes nothing outside two places:
#   ~/.spark-os            the program, your settings and your apps (or the folder in SPARK_OS_HOME)
#   ~/.local/bin/spark-os  the command (or the folder in SPARK_OS_BIN)
# Run it from a copy of the repo and it uses that copy. Run it again to update. Any words after it go to `spark-os`, e.g. ./install.sh install all
set -eu
HOME_DIR="${SPARK_OS_HOME:-$HOME/.spark-os}"
BIN_DIR="${SPARK_OS_BIN:-$HOME/.local/bin}"
SOURCE="${SPARK_OS_REPO:-https://github.com/sparkoslab/spark-os}"
say() { printf '%s\n' "$*"; }

command -v python3 >/dev/null 2>&1 || { say "Python 3.9 or newer is needed: https://www.python.org/downloads/"; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { say "Python 3.9 or newer is needed. This computer has $(python3 -V)."; exit 1; }
if [ "$(uname)" = Darwin ] && [ "$(command -v git)" = /usr/bin/git ] && ! xcode-select -p >/dev/null 2>&1; then
  say "git is needed. Run: xcode-select --install"; exit 1
fi
command -v git >/dev/null 2>&1 || { say "git is needed. Install the package called git, then run this again."; exit 1; }

HERE=""
case "$0" in *install.sh) HERE=$(cd "$(dirname "$0")" && pwd) ;; esac
if [ -n "$HERE" ] && [ -f "$HERE/spark_os/cli.py" ]; then
  APP="$HERE"
else
  APP="$HOME_DIR/program"
  mkdir -p "$HOME_DIR"; chmod 700 "$HOME_DIR"
  if [ -d "$APP/.git" ]; then git -C "$APP" pull --ff-only --quiet; else git clone --quiet --depth 1 "$SOURCE" "$APP"; fi
fi

CMD="$BIN_DIR/spark-os"
if [ -e "$CMD" ] && ! grep -q "made by the Spark OS installer" "$CMD"; then
  say "$CMD already exists and isn't ours, so it was left alone. Set SPARK_OS_BIN to another folder and run this again."; exit 1
fi
mkdir -p "$BIN_DIR"
quoted=$(printf '%s' "$APP" | sed "s/'/'\\\\''/g")
{
  say "#!/bin/sh"
  say "# made by the Spark OS installer"
  # not `python3 -m`: that would load code from whatever folder you happen to be in
  say "exec python3 -c 'import sys; sys.path[0] = sys.argv.pop(1); from spark_os.cli import main; sys.exit(main())' '$quoted' \"\$@\""
} > "$CMD.new"
chmod 755 "$CMD.new"
mv "$CMD.new" "$CMD"
say "Spark OS is installed."
if [ $# -gt 0 ]; then exec "$CMD" "$@"; fi
say ""
"$CMD" doctor || true
say ""
case ":$PATH:" in *":$BIN_DIR:"*) S="spark-os" ;; *) S="$CMD"; say "$BIN_DIR isn't on your PATH, so use the full name of the command:" ;; esac
say "  $S serve --demo     look around, nothing is downloaded"
say "  $S install all      get the apps (about 200 MB)"
say "  $S up               start them"
