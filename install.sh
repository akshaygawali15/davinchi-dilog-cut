#!/usr/bin/env bash
# Automated Installer for DaVinci Dialog Cut (macOS / Linux)
# Supports Universal (~/.agents/skills), Claude Code, Google Antigravity, Codex, Cursor, Windsurf

set -euo pipefail

SKILL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_NAME="davinchi-dilog-cut"

install_target() {
  local name="$1"
  local base="$2"
  local dest="$3"
  local force="${4:-false}"

  if [[ "$force" == "true" || -d "$base" ]]; then
    mkdir -p "$dest"
    cp -f "$SKILL_ROOT/SKILL.md" "$dest/"
    cp -f "$SKILL_ROOT/README.md" "$dest/"
    cp -f "$SKILL_ROOT/requirements.txt" "$dest/"
    cp -f "$SKILL_ROOT/LICENSE" "$dest/"
    rm -rf "$dest/scripts"
    cp -R "$SKILL_ROOT/scripts" "$dest/scripts"
    echo "[OK] Installed for $name: $dest"
  else
    echo "[SKIP] $name not detected ($base missing)."
  fi
}

install_target "Universal Agents (~/.agents)" "$HOME/.agents" "$HOME/.agents/skills/$SKILL_NAME" "true"
install_target "Google Antigravity (~/.gemini)" "$HOME/.gemini" "$HOME/.gemini/config/skills/$SKILL_NAME"
install_target "Claude Code (~/.claude)" "$HOME/.claude" "$HOME/.claude/skills/$SKILL_NAME"
install_target "OpenAI Codex (~/.codex)" "$HOME/.codex" "$HOME/.codex/skills/$SKILL_NAME"
install_target "Cursor (~/.cursor)" "$HOME/.cursor" "$HOME/.cursor/skills/$SKILL_NAME"
install_target "Windsurf (~/.codeium/windsurf)" "$HOME/.codeium/windsurf" "$HOME/.codeium/windsurf/skills/$SKILL_NAME"

echo ""
echo "Done! Install Python dependencies with:"
echo "  pip install -r \"$SKILL_ROOT/requirements.txt\""
