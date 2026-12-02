#!/usr/bin/env bash
# Install Claude Quota Widget for the current user (no sudo).
#   ./install.sh              copy to ~/.local/share/claude-quota-widget, add an app-menu entry
#   ./install.sh --autostart  also start it at login
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/claude-quota-widget"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/claude-quota-widget"

if ! /usr/bin/python3 -c "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk" 2>/dev/null; then
  echo "GTK 3 for Python is missing. On Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-3.0 python3-gi-cairo" >&2
  exit 1
fi
command -v claude >/dev/null || echo "note: 'claude' (Claude Code CLI) is not on PATH; local accounts need it" >&2

mkdir -p "$DEST" "$APPS" "$CONF"
cp "$SRC/claude_quota_widget.py" "$SRC/claude_quota_probe.py" "$DEST/"
[ -f "$CONF/config.json" ] || cp "$SRC/config.example.json" "$CONF/config.example.json"
sed "s#@DEST@#$DEST#g" "$SRC/claude-quota-widget.desktop.in" > "$APPS/claude-quota-widget.desktop"
if [ "${1:-}" = "--autostart" ]; then
  mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
  cp "$APPS/claude-quota-widget.desktop" "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/"
  echo "autostart enabled"
fi
echo "installed to $DEST"
echo "config: $CONF/config.json (example: $CONF/config.example.json); start: /usr/bin/python3 $DEST/claude_quota_widget.py"
