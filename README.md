# dotfiles

Managed with [chezmoi](https://www.chezmoi.io/). Windows (PowerShell 7) and Linux / WSL (zsh).

## New machine

```sh
# Windows
winget install twpayne.chezmoi
# Linux / WSL
sh -c "$(curl -fsLS get.chezmoi.io)" -- -b ~/.local/bin

chezmoi init --apply EnderWolf50
```

`init` asks a few questions once (see `.chezmoi.toml.tmpl`) and writes
`~/.config/chezmoi/chezmoi.toml`.

Windows: every apply installs the tools in `.chezmoidata/tools.toml` that are missing (scoop / winget /
npm / PSGallery / go / a tool's own installer script, `run_before_install-tools.ps1`). In a PowerShell window, `tools -Missing` lists
what is still not installed. Creating the `%LOCALAPPDATA%\nvim` symlink needs Developer Mode
(or an elevated shell).

Linux / WSL: every apply installs zsh (apt, made the login shell), Homebrew, and the `brew` / `cask` /
`npm` packages in `tools.toml` that are missing (`run_before_install-tools.sh`); the first one asks for
the sudo password. After the files, `run_onchange_after_mise-install.*` installs the tools in
the shared mise config (`dot_config/mise/config.toml.tmpl`: node, uv, java on a java machine, ...), on Windows too.

## Layout

| Path | What |
|---|---|
| `.chezmoidata/themes.toml` | The one color scheme (vesper) for every tool that has colors |
| `.chezmoidata/prompt.toml` | starship symbol presets (`unicode` / `ascii`) |
| `.chezmoidata/tools.toml` | Programs the PowerShell profile and Claude Code use (CLIs, language servers by `lang`); npm-registry ones install with `pnpm add -g` |
| `.chezmoidata/statusline.toml` | Claude Code statusline options (`preset` layout, `theme` colors, `icons`) |
| `.chezmoidata/skills.toml` | Global agent skills (`skills` CLI), as folder paths inside each source repo; `run_onchange_after_sync-skills.*` installs the missing ones from GitHub, runs `skills update` (only changed folders reinstall) and removes the rest, on change and on the first apply of each day |
| `run_onchange_after_gwscli-skill.*` | Installs the skill embedded in the `gwscli` binary (Google Drive, Gmail, Docs, Sheets and more) into `~/.agents/skills` (Codex, agy) and `~/.claude/skills` (CC), on the first apply of each day |
| `.chezmoidata/plugins.toml`, `dot_agents/sync-plugins.py.tmpl` | Shared native plugin catalog for CC, Codex and Antigravity (agy); every apply installs missing entries, preserves local disabled choices, and uses host-specific refs/sparse checkouts; agy installs from CC's installed copy |
| `.chezmoidata/claude.toml` | Claude Code settings kept the same everywhere: set / merged / seeded / appended keys of `settings.json`, the user-scope MCP servers (`[claude.mcp]`, registered in CC and agy by `run_onchange_after_claude-mcp.*` and merged into Codex by `sync-settings.py`; a server's `windows.args` are appended on Windows only, `~/` becoming the home directory). Removing a key here does not remove it from `settings.json` |
| `.chezmoitemplates/agent-instructions.md.tmpl` | Shared global instructions, rendered as `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md` and `~/.gemini/AGENTS.md` (agy's global rules), with tool-specific adapters |
| `dot_agents/usage-snapshot.py` | `~/.agents/usage-snapshot.py`: each provider's 5-hour and weekly quota (Claude Code login, Codex, agy) with reset time, pace and verdict; the shared instructions run it before delegating across providers. In Claude Code a `PreToolUse` hook on T3's `delegate_task` (`[claude.append.hooks]`) also runs it with `--hook` and denies a target whose quota is blocked; Codex and agy have only the instruction |
| `dot_codex/`, `run_after_codex-settings.*` | Codex instructions and a comment-preserving settings sync helper; every apply merges shared MCP connections, Claude instruction fallback and shared shell environment into the local Codex config |
| `.chezmoitemplates/pwsh/` | PowerShell profile fragments, assembled by `Documents/PowerShell/Microsoft.PowerShell_profile.ps1.tmpl`; `*.local.ps1` there is machine-local and git-ignored |
| `dot_config/` | starship, nvim (LazyVim), lazygit, herdr, ripgrep (Claude Code sessions only, via `RIPGREP_CONFIG_PATH`): shared by Windows and Linux |
| `.chezmoitemplates/go-env`, `AppData/Roaming/go/env.tmpl`, `dot_config/go/env.tmpl` | Go's own settings file (`go env -w` writes the same file), one template rendered where each OS reads it: `GOPRIVATE` for the private modules `tools.toml` installs with `go install` |
| `dot_claude/` | Claude Code: `CLAUDE.md` (your own instructions), agents, `rules/pstack-models.md` (pstack's model per role; `/pstack:setup-pstack` rewrites the target, then `chezmoi re-add ~/.claude/rules/pstack-models.md`), statusline, theme (`custom:vesper`, one file per theme), and the `settings.json` keys from `claude.toml` (the rest of that file, such as `autoMode.environment`, stays Claude Code's) |
| `private_dot_zshrc`, `private_dot_zimrc`, `dot_zprofile`, `dot_tmux.conf.tmpl` | Linux / WSL shell |
| `dot_local/bin/executable_cua-driver`, `dot_claude/skills/symlink_cua-driver.tmpl` | WSL only: run the Windows cua-driver (paths in `call` JSON turned into Windows paths) and link the skill its `skills install` fetched, so a WSL agent drives the Windows desktop |
| `.chezmoiignore` | What each OS skips |
| `dot_config/git/ignore` | Ignored in every repository: `.claude/worktrees/`, Claude Code's own worktree folder. Worktrees agents make by hand go under `git config agent.worktreeRoot`, which `chezmoi init` asks for on each machine |
| `run_after_claude-settings-drift.*` | After every apply, lists the plugins and marketplaces in `~/.claude/settings.json` that `claude.toml` does not know (a removal made on another machine, or a local `/plugin` install), and on a terminal asks whether to remove each one. `[claude.local]` in `claude.toml` holds the ones a machine keeps on purpose |
| `run_onchange_after_update-check.*` | On the first apply of each day, prints what has an update (each outdated package from `bump -l`, and cua-driver's own check on Windows) without updating anything |
| `.github/check.py` | Renders every target (`chezmoi archive`) and syntax-checks it, and pins how `modify_settings.json` appends lists; the pre-commit hook (`.lefthook.yml`, enable with `lefthook install`) runs it on this OS, CI on Linux |

## Agent hosts

Three agents share this setup: Claude Code (CC), Codex and Antigravity (`agy`). A change to anything they
share (MCP servers, plugins, skills, instructions) names all three: what each host gets, or why one is left out.

| Shared piece | CC | Codex | agy |
|---|---|---|---|
| MCP servers, `[claude.mcp]` | `claude mcp add -s user` | `~/.codex/config.toml` via `sync-settings.py` | `agy mcp add` (`~/.gemini/config/mcp_config.json`) |
| Plugins, `plugins.toml` | marketplace install | marketplace install | `agy plugin install <CC's installed copy>`, which converts it |
| Skills, `skills.toml` | linked from `~/.agents/skills` | `~/.agents/skills` | `~/.agents/skills` (discovered since agy 1.5.16) |
| `gwscli` skill, `run_onchange_after_gwscli-skill.*` | own copy in `~/.claude/skills` | `~/.agents/skills` | `~/.agents/skills` |
| Global instructions | `~/.claude/CLAUDE.md` | `~/.codex/AGENTS.md` | `~/.gemini/AGENTS.md` (`dot_gemini/`) |

agy has no command to add a Claude Code marketplace, so `sync-plugins.py` installs each plugin declared for
agy from the copy CC installed, and reinstalls it when CC's version changes. A plugin for agy therefore
lists `claude` in its hosts too. The conversion keeps skills, agents and MCP servers and maps hooks to agy's
events (`Bash` becomes `run_command`); hooks with no agy equivalent are skipped with a warning at install.
A converted hook still reads Claude Code's input and answers in its format, which agy ignores, so a plugin whose
hooks matter in agy ships `.antigravity-plugin/plugin.json` and its own root `hooks.json`; agy then loads that
instead of converting. guards and skill-patches do (EnderWolf50/claude-plugins); Impeccable's engine reads agy's
input itself.
agy needs a Google sign-in on first run (`agy`).

## Claude Code and Codex

Both agents use the same global instructions and skills. Edit the shared instructions in
`.chezmoitemplates/agent-instructions.md.tmpl`; its adapters keep Claude's tool names and model aliases
out of Codex instructions. The existing skills sync installs into `~/.agents/skills` for Codex and links
them for Claude Code. In Codex, use `$skill-name` or `/skills`; Claude's `/skill-name` syntax is not copied.
The Codex skill-patches plugin injects matching patches for explicit skill mentions, observed skill
file reads and matching MCP calls. The global instructions retain a fallback for implicit skill
activation with no observable read and for project patches.

Every apply runs `uv run --no-project --script ~/.codex/sync-settings.py`. The script pins TOML Kit
in its inline dependency metadata and merges only:

- `CLAUDE.md` into `project_doc_fallback_filenames`, keeping existing fallbacks. Codex discovers it
  only where `AGENTS.md` is absent, and leaves its `@path` imports as text; the global instructions
  tell Codex to read those files itself.
- MCP connection fields from `[claude.mcp]` in `.chezmoidata/claude.toml` (currently isolated
  Playwright and `playwright-ext`, which drives the user's own browser through the Playwright
  Extension). Each shared server also gets `startup_timeout_sec` from Claude Code's `MCP_TIMEOUT` when it has none. Other servers, and policy fields such as `enabled` or a local `startup_timeout_sec` on shared servers, stay local.
- `LEFTHOOK_OUTPUT` from Claude into Codex's shell environment.
- The shared theme into `tui.theme` and desktop dark chrome accent, background and foreground.
  `dot_codex/themes/vesper.tmTheme.tmpl` generates CLI highlighting from the same palette; desktop
  syntax highlighting stays on its existing built-in code theme. Fonts, light theme, contrast,
  transparency and system/light/dark selection remain local.

`~/.codex/config.toml` remains a local file: models, providers, unrelated desktop preferences, hooks, trust,
plugins and unrelated settings and comments are preserved. Before each change the helper backs
it up; unchanged applies do not rewrite it. Every backup goes through `.chezmoitemplates/backup-file.py` into
`~/.local/state/config-backups/<parent>--<name>-<hash>/`, where `origin.txt` names the original path, and is followed by a prune
of the whole folder: a file keeps at most its five newest different versions, none older than 30 days. Agents back a file up by
hand with `uv run --no-project --script ~/.agents/backup.py <file>`; without a file it lists every backup. Removing an MCP
entry from the shared list does not delete its existing registration from either agent.

Restart Codex or start a new CLI session after applying. This setup covers local Codex installations;
hosted sessions and third-party harnesses may supply their own instructions, tools and configuration.
The personal agents under `dot_claude/agents/` also generate Codex TOML definitions from the
same descriptions and bodies. They inherit the Codex session model, map the source effort, and load
required skills through instructions. CC tool allowlists and a separate read-only sandbox are not
recreated; parent session permissions still apply. Auto mode and statusline remain separate.
The native security bridge preserves Stop-review-off and uses Codex for commit/push reviews; it
cannot wake an idle thread like CC asyncRewake. Custom security rules, dynamic Git wrappers and
full baseline suppression remain unbridged.
See the plugin READMEs for coverage and failure behavior.

## Native agent plugins

Declare a plugin once in `.chezmoidata/plugins.toml`, with its hosts and marketplace source. The shared
catalog currently installs guards, skill-patches, Impeccable, pstack (CC and agy only) and notion (CC only)
through native CC/Codex/agy CLIs. Sparse paths (`claude_sparse`, `codex_sparse`) avoid cloning unrelated files.
On Windows, agy's converter keeps only a hook's POSIX `command` and runs it through cmd.exe, so the helper copies
each Claude Code `commandWindows` back into the converted `hooks.json` (plugins with their own `.antigravity-plugin` are left alone).
CC marketplace declarations and seeded enablement come from this same catalog, replacing the entries
previously kept in `claude.toml`. Other CC plugins and marketplaces remain in that file.

`chezmoi apply` runs the shared helper after files are installed. It checks live native inventories,
installs missing entries and updates declared ones, skips absent hosts, preserves local disabled choices, and leaves unrelated
plugins alone. Hosts run in the order CC, Codex, agy, since agy installs from CC's copies. A failed install exits nonzero and is retried by the next apply. Native CLIs own caches;
the helper backs up configuration/registries before changing them (pruned to the five newest, none older than 30 days)
and never edits hook trust records.
Removing a declaration does not uninstall anything. To preview, or to install without updating:

```powershell
uv run --no-project --script "$HOME/.agents/sync-plugins.py" --dry-run
uv run --no-project --script "$HOME/.agents/sync-plugins.py" --no-update   # only install missing entries
```

Nothing is pinned. Every apply updates the declared marketplaces and plugins in CC and Codex (CC marketplaces
also set `autoUpdate`), and agy reinstalls a plugin when CC's version changes. Updates preserve disabled plugins.
A Codex hook whose definition changed needs trusting again. Installing these hooks does not trust them: open Codex `/hooks`, review the
definitions and trust those you want active, then start a new chat. Third-party hook behavior still
depends on its upstream package and OS; installation/inventory checks do not prove a hook ran.

Verified against the official [instruction discovery guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md),
[configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference), and
[skills guide](https://learn.chatgpt.com/docs/build-skills).
Run `python .github/check.py` and `uv run --no-project --script .github/check-codex.py` to validate
rendered files, settings preservation, backups, idempotency and the instructions for both OSes.
`python .github/check-agent-plugins.py` validates reconciliation, sparse arguments, local disablement,
catalog migration and generated agents without installing anything.

## Per-machine overrides

Skills marked `personal = true` in `.chezmoidata/skills.toml` install only on machines with
`data.personal = true`; unset `personal` is treated as false. The Dalamud skills are not listed
there: the DalamudPlugins home repo installs them per project from its own `skills-lock.json`
(`pnpm dlx skills@latest experimental_install` in that repo).

Work-only skills (`merge-pr`) are marked `work = true` the same way and install only on machines
with `data.work = true`. On a machine set up before the `work` question existed, run
`chezmoi init --no-tty --promptBool "Work machine (installs work-only skills, such as merge-pr)=true"` (or `=false`) once to record the answer: `--promptBool` matches the prompt text, so `work=true` leaves `--no-tty` failing on EOF.

Agent LSP plugins and the `languages` machine selector have been retired. An audit on 2026-10-16
found zero LSP tool calls across 488 retained CC JSONL files and 231 sessions with tool calls on this
Windows machine; this does not measure editor LSP use or deleted/other-machine sessions. Language-server
install entries are removed, while development runtimes, the Java JDK, existing Swift installations and editor
settings stay independent. Existing machines can remove obsolete `data.languages` and uninstall
their CC LSP plugins; removing a source declaration alone never uninstalls system packages.

In `~/.config/chezmoi/chezmoi.toml`:

```toml
[data]
theme = "other"          # a theme defined in themes.toml

[data.prompt]
preset = "ascii"

[data.statusline]
preset = "lean"        # layout: vesper | lean | rainbow | classic
theme = "p10k"         # colors: vesper (themes.toml) | p10k
icons = false          # terminal font without Nerd Font glyphs
```
