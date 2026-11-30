"""PostToolUse hook: after a README edit, remind Claude to sync the other language."""
import json
import os
import sys
from pathlib import Path

PAIR = {"README.md": "README.pt-BR.md", "README.pt-BR.md": "README.md"}

try:
    edited = Path(json.load(sys.stdin)["tool_input"]["file_path"]).resolve()
except (ValueError, KeyError, TypeError):
    sys.exit(0)

root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).parents[2]).resolve()
if edited.parent == root and edited.name in PAIR:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "additionalContext": f"{edited.name} was edited. Follow the sync-readme skill in this turn so that "
                             f"{PAIR[edited.name]} matches. If this edit was itself the sync, only run the check.",
    }}))
