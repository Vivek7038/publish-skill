---
name: publish-skill
version: 1.0.1
description: "Package one or more local Claude skills into a public GitHub repo that anyone can install, as a Claude Code plugin (/plugin marketplace add owner/repo) or into any agent with npx skills add owner/repo. Audits for secrets and company / personal data first, builds the repo layout (skills/<name>/, .claude-plugin manifests, README, LICENSE), validates, test-installs, then commits and pushes with the right git identity. Use when the user says 'publish my skill', 'open source this skill', 'put this skill on GitHub', 'package my skills', 'make this skill installable', or triggers /publish-skill. Also for pushing an update to a skill repo made this way."
---

# publish-skill

Turn local skill folders into a GitHub repo people can install from anywhere.
`<skill>` below is this file's folder. `python3 <skill>/scripts/package.py --help`; every command prints one JSON line.

## Resulting repo

```
<repo>/
  .claude-plugin/plugin.json        Claude Code plugin manifest
  .claude-plugin/marketplace.json   makes the repo its own marketplace ("source": "./")
  skills/<skill-name>/SKILL.md      one folder per skill, with its scripts/, references/, templates/
  README.md  LICENSE  .gitignore
```

This one layout serves all three install routes: `/plugin marketplace add owner/repo` + `/plugin install
<plugin>@<marketplace>`, `npx skills add owner/repo` (finds `skills/*/SKILL.md`, works for Claude Code, Cursor, Codex,
OpenCode and others), and a manual copy of `skills/<name>` into `~/.claude/skills/`.

## Workflow (in this order)

1. **Gather.** From the request, or ask once in one message:
   - which skill folder(s) (resolve symlinks with `realpath`; skills often live in `~/.claude/skills` or `~/.agents/skills`),
   - the GitHub repo name and its SSH URL (an existing empty repo, or one to create),
   - which account. If the user has a skill or notes for git accounts (e.g. a `git-rules` skill with SSH host aliases
     and identities), load it and follow it; otherwise use their current `git config` and `gh auth status`, and ask
     if they have more than one GitHub account. Never guess the account for company work.
   - Repo folder: new folder `<parent of the source>/<repo-name>` unless the user names one.
2. **Audit (never skip).** Read **every** file in full; the scan is a backstop, not a substitute. Then run
   `package.py scan <skill-dir>... --deny <words>`, passing company, client, product and coworker names you know of
   (from their git-account notes, memory, the conversation: e.g. employer names). Sort each finding into:
   real secret or company / customer / personal data → must go; example values (`localhost`, sample geometry,
   `example.com`) → fine. Also look for things a regex can't catch: internal URLs, ticket IDs, real customer names in
   examples, private paths, hard-coded personal workflows. Show the user what you found (or "clean") and get agreement
   before editing anything in their skill. Junk files (`.DS_Store`, `__pycache__`, recordings, zips) are dropped by
   `scaffold`.
3. **Scaffold.** `package.py scaffold --out <repo-dir> --repo <repo-name> --owner <github-user> [--plugin <name>]
   [--author <name>] <skill-dir>...` It **copies** the skills (the installed originals keep working), reads each
   `SKILL.md` frontmatter, and writes the manifests, MIT LICENSE, `.gitignore` and a README with all install commands.
   Plugin names can't start with `claude-`, `anthropic-`, `cc-plugin-` (the script refuses; the repo name may still
   be `claude-…`). Default plugin name = the skill name for one skill.
4. **README.** Fill the placeholders (what it does, requirements). If a skill had its own README (`inner_readmes` in
   the output), merge the useful parts into the root README and delete the inner one; fix any paths in it to
   `skills/<name>/…`. Check any install instructions inside `SKILL.md` too.
5. **Validate and test-install.**
   - `claude plugin validate <repo-dir>` must end in `✔ Validation passed` (the icon warning is optional).
   - `claude plugin marketplace add <repo-dir>` → `claude plugin install <plugin>@<marketplace>` →
     `claude plugin details <plugin>` lists the skills → `claude plugin marketplace remove <marketplace>` (always
     clean up the test install).
   - Re-run `package.py scan <repo-dir>`; it should show nothing new.
6. **Git** (the account rules from step 1): `git init -b main`, set local `user.name` / `user.email` for the account, add the
   remote (if the user has SSH host aliases per account, rewrite a pasted `git@github.com:Owner/repo.git` to
   `git@<alias>:Owner/repo.git`), `git add .`, `git status --short` shows only intended files,
   `git ls-remote origin` works. **Commit, push and repo creation need the user's explicit go-ahead in this
   conversation.** If the repo doesn't exist, offer `gh repo create <owner>/<repo> --public` (check `gh auth status`
   is the right account) and run it only on a yes.
   **Then stop: create the repo empty, give the user its URL, and wait.** Push only after they look and say go,
   even if the request already said "push"; never create the repo and push in one step.
7. **Report.** Repo URL, commit author line, what the audit found, the three install commands, and anything not
   verified.

## Updating a published repo

Copy the changed skill files into `skills/<name>/` (or re-run `scaffold --force`; it keeps README, LICENSE and
`.gitignore`), **bump `version`** in `.claude-plugin/plugin.json` (installed users get updates by version), re-run the
audit on the changed files, validate, then commit and push on the user's go-ahead.

## Rules

- Never publish a file you haven't read. Never push before the audit is shown to the user.
- Never move or delete the user's original skill folders; scaffold copies.
- Never put secrets, tokens, `.env` files, recordings or personal paths in the repo.
- Keep the user's identity and SSH alias per their account rules; verify `git log --format='%an <%ae>'` after committing.
- Don't change the skill's behaviour while packaging; only paths and install notes.
