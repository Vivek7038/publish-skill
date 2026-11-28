# publish-skill

An agent skill that turns your local Claude skills into a public GitHub repo anyone can install, as a Claude Code
plugin or into any agent with `npx skills add`. Just say *"publish my X skill"*.

It checks every file for secrets, tokens, emails, internal URLs, home paths and company names first, builds the repo
(`skills/<name>/`, `.claude-plugin` manifests, README with install commands, MIT LICENSE), validates it with
`claude plugin validate`, test-installs it, then commits and pushes with your git identity (only when you say so).

## Skills

| Skill | What it does |
|---|---|
| `publish-skill` | Audit, package, validate and push local skills as an installable GitHub repo |

## Requirements

- Claude Code (for `claude plugin validate` and the test install) and git
- Python 3.9+ (standard library only)
- Optional: GitHub CLI `gh`, to create the repo for you

`scripts/package.py` also works on its own:

```bash
python3 skills/publish-skill/scripts/package.py scan path/to/my-skill --deny MyCompany
python3 skills/publish-skill/scripts/package.py scaffold --out ../my-skill-repo --repo my-skill-repo --owner <github-user> path/to/my-skill
```

## Install

### Claude Code plugin (recommended)

Inside Claude Code:

```
/plugin marketplace add Vivek7038/publish-skill
/plugin install publish-skill@vivek7038-publish-skill
```

Or from your shell:

```bash
claude plugin marketplace add Vivek7038/publish-skill
claude plugin install publish-skill@vivek7038-publish-skill
```

Skills then run as `/publish-skill:publish-skill`, or just ask for them in plain words.

### Any agent, with the skills CLI

```bash
npx skills add Vivek7038/publish-skill
```

Installs into Claude Code, Cursor, Codex, OpenCode and other agents that read `SKILL.md` skills. Add `-g` for a global
install or `-a claude-code` to pick one agent.

### Manually

```bash
git clone https://github.com/Vivek7038/publish-skill.git
cp -r publish-skill/skills/publish-skill ~/.claude/skills/
```

## Layout

| Path | What |
|---|---|
| `.claude-plugin/` | Claude Code plugin and marketplace manifests |
| `skills/<name>/SKILL.md` | The workflow the agent follows |

## License

[MIT](LICENSE)
