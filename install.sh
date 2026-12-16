#!/usr/bin/env sh
set -eu

REPO_URL="git+https://github.com/karimgamin2000-beep/MonoShell-harness"

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

echo "Installing MonoShell-harness (monoshell / msh)..."
uv tool install --force "$REPO_URL"

echo "Done! Run 'monoshell' (or 'msh') in any project directory."
