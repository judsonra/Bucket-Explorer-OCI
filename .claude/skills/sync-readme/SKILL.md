---
name: sync-readme
description: Keeps README.md (English, primary) and README.pt-BR.md (Brazilian Portuguese) in sync. Use EVERY time either README is created, edited, or about to be edited, including as a side effect of a code change, and when the user asks to translate, sync or update the README. Use in the same turn, before reporting the work as done or committing.
---

# Sync README translations

| File | Language | Role |
|---|---|---|
| `README.md` | English | primary |
| `README.pt-BR.md` | Brazilian Portuguese | secondary |

A change to either file must reach the other in the same turn. Sync works both ways;
"primary" only decides conflicts.

## Steps

1. Find what changed: `git diff HEAD -- README.md README.pt-BR.md`, plus the edits made
   in this conversation.
2. Read the matching section of the other file. Follow the repository's `AGENTS.md`, if any:
   make localized edits, never rewrite the whole file for a small change.
3. Transfer each change, including removals, to the same place in the other file.
   - Only one file changed: that file is the source.
   - Both changed in different places: carry each change across.
   - Both changed in the same place with different meanings: ask the user.
   - Text removed from one file that was edited in the other: ask the user.
4. Check the result (below), then tell the user which sections were synced.
   Do not commit or push unless the user asked for it.

## Translation rules

- Translate meaning, naturally and concisely. Add nothing and drop nothing.
- Keep unchanged: code, commands, paths, URLs, environment variables, IAM permissions,
  error codes and product names. Translate comments inside code blocks.
- Interface labels must match the app: English labels are the keys in
  `locales/pt-BR.json`, Portuguese labels are the values. Never invent a label.
- Internal anchors follow the heading in that file's language
  (`#required-permissions-iam-policy` / `#permissões-necessárias-policy-iam`).
- Keep the language switcher under the title of each file:
  - `README.md`: `**English** | [Português (Brasil)](README.pt-BR.md)`
  - `README.pt-BR.md`: `[English](README.md) | **Português (Brasil)**`

## Check

Both files must have the same structure. The counts printed for each must be equal:

```bash
for f in README.md README.pt-BR.md; do
  echo "$f: headings=$(grep -c '^#\+ ' "$f") table_rows=$(grep -c '^|' "$f") bullets=$(grep -c '^ *- ' "$f") steps=$(grep -c '^[0-9]\+\. ' "$f") fences=$(grep -c '^```' "$f")"
done
```

Equal counts do not prove the translation is right: also reread the translated sections
against the source and confirm every internal link points to an existing heading.
