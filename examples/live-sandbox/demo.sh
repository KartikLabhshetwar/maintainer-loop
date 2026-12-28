#!/usr/bin/env bash
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill="$here/../../skills/live-sandbox"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

git init -q -b main "$work/main"
cd "$work/main"
git config user.name demo
git config user.email demo@example.com
cp "$here/before/store.py" . && git add . && git commit -qm "delete once"
git worktree add -q -b fix "$work/fix"
cp "$here/after/store.py" "$work/fix/" && git -C "$work/fix" commit -qam "delete until nothing is left"

for side in main fix; do
  result="$(PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$work/$side" python3 -m pytest -q -p no:cacheprovider "$here/test_store.py")"
  echo "mocked unit test on $side: ${result##*$'\n'}"
done

echo
python3 "$skill/sandbox.py" --dir "$skill/template" prove "$here/scenarios/delete_all_leaves_rows.py" \
  --base "$work/main" --head "$work/fix" --out "${1:-$work/record.json}"
