#!/usr/bin/env python3
"""Package local skills into a public GitHub repo that installs as a Claude Code plugin and with `npx skills add`.

Standard library only. Every command prints one line of JSON ({"ok": true, ...} or {"ok": false, "error": ...}).

  package.py scan <path>... [--deny WORD ...]         look for secrets, personal / company data, junk files
  package.py scaffold --out <repo-dir> --repo <repo-name> --owner <github-owner> [--plugin <name>]
                      [--author <name>] [--license MIT] <skill-dir>...
                                                      copy skills into <repo-dir>/skills/ and write the plugin
                                                      manifests, LICENSE, .gitignore and a README (if missing)
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import sys

JUNK_NAMES = {".DS_Store", "Thumbs.db", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv"}
JUNK_SUFFIXES = (".pyc", ".log", ".pid", ".mov", ".mp4", ".zip", ".skill")
SENSITIVE_NAMES = re.compile(r"^(\.env(\..*)?|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|credentials.*|.*\.p12|.*\.sqlite3?|.*\.db)$", re.I)
MAX_FILE_BYTES = 5 * 1_048_576
RESERVED_PREFIXES = ("claude-", "anthropic-", "anthropics-", "cc-plugin-")
RESERVED_NAMES = {"claude", "anthropic", "anthropics", "claude-code", "claude-mods"}

PATTERNS = {
    "private_key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "aws_key": r"\bAKIA[0-9A-Z]{16}\b",
    "github_token": r"\b(ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b",
    "slack_token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b",
    "openai_or_anthropic_key": r"\bsk-(ant-)?[A-Za-z0-9_-]{20,}\b",
    "google_api_key": r"\bAIza[0-9A-Za-z_-]{35}\b",
    "jwt": r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b",
    "assignment_secret": r"(?i)\b(api[_-]?key|secret|password|passwd|token|auth)\b\s*[:=]\s*['\"][^'\"\s]{8,}['\"]",
    "email": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
    "home_path": r"(/Users/[^/\s'\"]+|/home/[^/\s'\"]+|C:\\Users\\[^\\\s'\"]+)",
    "url": r"https?://[^\s'\")<>\]]+",
    "ip_address": r"\b(?:10|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\b",
}
# Hosts that are fine to appear in a public skill.
SAFE_HOSTS = re.compile(r"^(localhost|127\.0\.0\.1|example\.(com|org)|.*\.localhost|.*\.test|github\.com|raw\.githubusercontent\.com|"
                        r"(docs\.|code\.)?claude\.(com|ai)|(docs\.)?anthropic\.com|agentskills\.io|skills\.sh|ffmpeg\.org|"
                        r"developer\.mozilla\.org|www\.w3\.org|schema\.org|npmjs\.com|www\.npmjs\.com|pypi\.org)$", re.I)
SAFE_EMAILS = re.compile(r"(^git@)|@(example\.(com|org)|users\.noreply\.github\.com)$", re.I)


def emit(ok: bool = True, **fields) -> None:
    print(json.dumps({"ok": ok, **fields}, separators=(",", ":")))


def die(message: str, **fields) -> None:
    emit(False, error=message, **fields)
    sys.exit(1)


def walk(root: str):
    if os.path.isfile(root):
        yield root
        return
    for current, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in dirs + files:
            yield os.path.join(current, name)


def reserved(name: str) -> bool:
    lowered = name.lower()
    return (lowered in RESERVED_NAMES or lowered.startswith(RESERVED_PREFIXES)
            or ("official" in lowered and ("claude" in lowered or "anthropic" in lowered)))


# ---------------------------------------------------------------- scan


def cmd_scan(args: argparse.Namespace) -> None:
    findings: list[dict] = []
    junk: list[str] = []
    files_read = 0
    deny = [re.compile(re.escape(word), re.I) for word in args.deny]
    for root in args.paths:
        if not os.path.exists(root):
            die(f"not found: {root}")
        for path in walk(root):
            name = os.path.basename(path)
            if name in JUNK_NAMES or name.endswith(JUNK_SUFFIXES):
                junk.append(path)
                continue
            if os.path.isdir(path):
                continue
            if SENSITIVE_NAMES.match(name):
                findings.append({"file": path, "kind": "sensitive_file_name", "match": name})
                continue
            size = os.path.getsize(path)
            if size > MAX_FILE_BYTES:
                findings.append({"file": path, "kind": "large_file", "match": f"{size / 1_048_576:.1f} MB"})
                continue
            try:
                with open(path, encoding="utf-8") as handle:
                    lines = handle.read().splitlines()
            except (UnicodeDecodeError, OSError):
                findings.append({"file": path, "kind": "binary_file", "match": name})
                continue
            files_read += 1
            for number, line in enumerate(lines, 1):
                checks = [(kind, re.compile(pattern)) for kind, pattern in PATTERNS.items()]
                checks += [("deny_word", pattern) for pattern in deny]
                for kind, pattern in checks:
                    for match in pattern.finditer(line):
                        text = match.group(0)
                        if kind == "url" and SAFE_HOSTS.match(re.sub(r"^https?://([^/:]+).*", r"\1", text)):
                            continue
                        if kind == "email" and SAFE_EMAILS.search(text):
                            continue
                        findings.append({"file": path, "line": number, "kind": kind, "match": text[:120]})
    emit(files_read=files_read, findings=findings, junk=junk,
         note="Every finding needs a human look: real secret / company data -> remove; example value -> keep. "
              "This scan is a backstop; still read every file.")


# ---------------------------------------------------------------- scaffold


def frontmatter(skill_md: str) -> dict:
    with open(skill_md, encoding="utf-8") as handle:
        text = handle.read()
    match = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    if not match:
        return {}
    fields = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith((" ", "\t")):
            fields[key.strip()] = value.strip().strip("'\"")
    return fields


def write(path: str, content: str, created: list[str], overwrite: bool = True) -> None:
    if os.path.exists(path) and not overwrite:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    created.append(path)


MIT = """MIT License

Copyright (c) {year} {author}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

GITIGNORE = """.DS_Store
.env
.env.local
.env*.local
node_modules
__pycache__/
*.pyc
.claude/
"""


def readme(repo: str, owner: str, plugin: str, marketplace: str, skills: list[dict], license_name: str) -> str:
    rows = "\n".join(f"| `{s['name']}` | {s['description'][:200]} |" for s in skills)
    first = skills[0]["name"]
    copy_lines = "\n".join(f"cp -r {repo}/skills/{s['name']} ~/.claude/skills/" for s in skills)
    return f"""# {repo}

<!-- One or two sentences: what this does and who it's for. -->

## Skills

| Skill | What it does |
|---|---|
{rows}

## Requirements

<!-- Tools, MCP servers, runtimes and OS support the skills need. Delete this section if none. -->

## Install

### Claude Code plugin (recommended)

Inside Claude Code:

```
/plugin marketplace add {owner}/{repo}
/plugin install {plugin}@{marketplace}
```

Or from your shell:

```bash
claude plugin marketplace add {owner}/{repo}
claude plugin install {plugin}@{marketplace}
```

Skills then run as `/{plugin}:{first}`, or just ask for them in plain words.

### Any agent, with the skills CLI

```bash
npx skills add {owner}/{repo}
```

Installs into Claude Code, Cursor, Codex, OpenCode and other agents that read `SKILL.md` skills. Add `-g` for a global
install or `-a claude-code` to pick one agent.

### Manually

```bash
git clone https://github.com/{owner}/{repo}.git
{copy_lines}
```

## Layout

| Path | What |
|---|---|
| `.claude-plugin/` | Claude Code plugin and marketplace manifests |
| `skills/<name>/SKILL.md` | The workflow the agent follows |

## License

[{license_name}](LICENSE)
"""


def cmd_scaffold(args: argparse.Namespace) -> None:
    owner, repo = args.owner, args.repo
    skills: list[dict] = []
    for source in args.skills:
        skill_md = os.path.join(source, "SKILL.md")
        if not os.path.isfile(skill_md):
            die(f"no SKILL.md in {source}")
        meta = frontmatter(skill_md)
        name = meta.get("name") or os.path.basename(os.path.normpath(source))
        if not meta.get("description"):
            die(f"{skill_md} has no description in its frontmatter; agents need it to know when to use the skill")
        skills.append({"source": os.path.realpath(source), "name": name, "description": meta["description"],
                       "version": meta.get("version", "1.0.0")})
    names = [s["name"] for s in skills]
    if len(set(names)) != len(names):
        die("two skills share a name", names=names)

    plugin = args.plugin or (names[0] if len(skills) == 1 else re.sub(r"-skills?$", "", repo))
    if reserved(plugin):
        die(f"plugin name '{plugin}' is reserved by Claude Code (no 'claude-', 'anthropic-', 'cc-plugin-' prefix); "
            "pass --plugin with a name for what it does")
    marketplace = f"{owner.lower()}-{plugin}"
    out = os.path.abspath(args.out)
    if os.path.exists(os.path.join(out, "skills")) and not args.force:
        die(f"{out}/skills already exists; pass --force to copy over it")

    created: list[str] = []
    for skill in skills:
        target = os.path.join(out, "skills", skill["name"])
        if os.path.realpath(target) == skill["source"]:
            continue
        shutil.copytree(skill["source"], target, dirs_exist_ok=True, symlinks=False,
                        ignore=shutil.ignore_patterns(*JUNK_NAMES, "*.pyc", ".git"))
        created.append(target)

    homepage = f"https://github.com/{owner}/{repo}"
    description = skills[0]["description"] if len(skills) == 1 else f"{len(skills)} agent skills: {', '.join(names)}"
    description = description[:300]
    author = args.author or owner
    plugin_json = {
        "name": plugin, "version": skills[0]["version"] if len(skills) == 1 else "1.0.0", "description": description,
        "author": {"name": author, "url": f"https://github.com/{owner}"},
        "homepage": homepage, "repository": homepage, "license": args.license,
    }
    marketplace_json = {
        "name": marketplace, "description": f"{repo} by {owner}",
        "owner": {"name": author, "url": f"https://github.com/{owner}"},
        "plugins": [{"name": plugin, "source": "./", "description": description}],
    }
    write(os.path.join(out, ".claude-plugin", "plugin.json"), json.dumps(plugin_json, indent=2) + "\n", created)
    write(os.path.join(out, ".claude-plugin", "marketplace.json"), json.dumps(marketplace_json, indent=2) + "\n", created)
    if args.license == "MIT":
        write(os.path.join(out, "LICENSE"), MIT.format(year=datetime.date.today().year, author=author), created, overwrite=False)
    write(os.path.join(out, ".gitignore"), GITIGNORE, created, overwrite=False)
    write(os.path.join(out, "README.md"), readme(repo, owner, plugin, marketplace, skills, args.license), created,
          overwrite=False)
    inner_readmes = [os.path.join(out, "skills", n, "README.md") for n in names
                     if os.path.isfile(os.path.join(out, "skills", n, "README.md"))]
    emit(repo_dir=out, plugin=plugin, marketplace=marketplace, skills=names, created=created,
         install_claude=f"/plugin marketplace add {owner}/{repo} && /plugin install {plugin}@{marketplace}",
         install_any_agent=f"npx skills add {owner}/{repo}",
         inner_readmes=inner_readmes,
         next="Fill README placeholders (merge inner_readmes into it), then: claude plugin validate <repo_dir>")


# ---------------------------------------------------------------- cli


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan")
    scan.add_argument("paths", nargs="+")
    scan.add_argument("--deny", nargs="*", default=[], help="extra words to flag: company, client, product, real names")
    scan.set_defaults(run=cmd_scan)

    scaffold = sub.add_parser("scaffold")
    scaffold.add_argument("skills", nargs="+", help="skill folders, each holding a SKILL.md")
    scaffold.add_argument("--out", required=True, help="repo folder to create")
    scaffold.add_argument("--repo", required=True, help="GitHub repo name")
    scaffold.add_argument("--owner", required=True, help="GitHub user or org")
    scaffold.add_argument("--plugin", help="plugin name; default the skill name (one skill) or the repo name")
    scaffold.add_argument("--author", help="name for LICENSE and manifests; default --owner")
    scaffold.add_argument("--license", default="MIT")
    scaffold.add_argument("--force", action="store_true")
    scaffold.set_defaults(run=cmd_scaffold)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
