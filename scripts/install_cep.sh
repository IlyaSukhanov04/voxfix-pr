#!/usr/bin/env bash
# Installs the VoxFix panel for Premiere Pro on macOS.
#
#   bash scripts/install_cep.sh              link to this folder
#   bash scripts/install_cep.sh --copy       copy the files instead
#   bash scripts/install_cep.sh --uninstall  remove the panel
set -euo pipefail

id="com.voxfix.pr"
source_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/../cep-panel" && pwd)"
extensions="${VOXFIX_EXTENSIONS_DIR:-$HOME/Library/Application Support/Adobe/CEP/extensions}"
target="$extensions/$id"
mode="link"

for arg in "$@"; do
  case "$arg" in
    --copy) mode="copy" ;;
    --uninstall) mode="uninstall" ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

if [[ "$(uname -s)" != "Darwin" && -z "${VOXFIX_EXTENSIONS_DIR:-}" ]]; then
  echo "This script is for macOS. On Windows, run scripts/install_cep.ps1." >&2
  exit 1
fi

if [[ -L "$target" ]]; then
  rm "$target"
elif [[ -e "$target" ]]; then
  if ! grep -qs "$id" "$target/CSXS/manifest.xml"; then
    echo "$target exists but is not VoxFix. Move it away and run this again." >&2
    exit 1
  fi
  rm -r "$target"
fi

if [[ "$mode" == "uninstall" ]]; then
  echo "VoxFix removed. PlayerDebugMode was left as it is, since other extensions may need it."
  exit 0
fi

if [[ "$(uname -s)" == "Darwin" ]]; then
  # CEP 11 ships with Premiere Pro 22 to 24, CEP 12 with 25.
  for version in 11 12; do
    defaults write "com.adobe.CSXS.$version" PlayerDebugMode 1
  done
  killall -u "$USER" cfprefsd 2>/dev/null || true # apply the setting without logging out
fi

mkdir -p "$extensions"
if [[ "$mode" == "copy" ]]; then
  cp -R "$source_dir" "$target"
else
  ln -s "$source_dir" "$target"
fi

echo "VoxFix installed at $target"
echo "Restart Premiere Pro, then open Window > Extensions > VoxFix."
