# My Multi-Agent Setup

Run Claude Code and Codex in separate terminal panes, each with its own sign-in and conversation. Choose your platform:

**[Linux with Warp](#linux-with-warp)** · **[macOS with cmux](#macos-with-cmux)**

## Linux with Warp

Session Composer for Linux opens Claude Code and Codex side by side in [Warp](https://www.warp.dev/), each with its own account, in the project you pick.

[![Claude Personal explains is_active on the left while Codex Personal suggests an exact-expiry test on the right, each with its HUD](docs/screenshots/linux-warp-huds.png)](warp/README.md#step-6-work-with-two-agents)

### Quick start in 5 steps

**Step 1. Check your computer.** Install Warp (Stable), open it and finish its welcome screens. You also need Git, Python 3.11+, uv, jq, xdg-utils, and Claude Code, Codex or both. [How to check](warp/README.md#step-1-check-your-computer)

**Step 2. Install.** In Warp, go to the folder where you keep code and run:

```bash
git clone https://github.com/ashkanRmk/my-multi-agent-setup.git && ./my-multi-agent-setup/install-linux.sh
```

**Step 3. Sign in.** Run each command on its own and finish the browser sign-in before the next one:

```bash
claude-personal login
```

```bash
codex-personal login
```

**Step 4. Add your project.** Open **Session Composer** from your applications menu (or run `session-composer`). Click **+ Add project** and choose your code folder.

[![Session Composer with three projects, a saved Personal team, four account cards, a task and Open in Warp](docs/screenshots/linux-composer.png)](warp/README.md#step-4-add-your-project)

**Step 5. Launch a team.** Click **+ New team**, name it **Personal**, choose **Side by side**, put **Claude Personal** on the left and **Codex Personal** on the right. Click **Save team**, then **Launch team**. Warp opens both agents in one tab. Click into each pane and give it a task.

**[Read the full step-by-step guide →](warp/README.md)**

### Features and how to use them

| Feature | How to use it | Guide |
| --- | --- | --- |
| **Start one agent with a task** | Pick a project and an account card, type a task, click **Open in Warp** (Ctrl+Enter). Choose the model and effort from the two menus beside it. | [Step 4](warp/README.md#try-one-agent-first) |
| **Teams of up to four agents** | Save a team per project in one of five layouts: single, side by side, stacked, three panes or 2 × 2 grid. Launch it with **Launch team**. | [Step 5](warp/README.md#step-5-launch-your-first-team), [Step 9](warp/README.md#step-9-bigger-teams-and-other-layouts) |
| **Add an agent mid-task** | Accounts already running show **● open**. Click another account, **Copy split command**, then paste it into a new Warp pane (Ctrl+Shift+D). | [Step 7](warp/README.md#step-7-add-an-agent-to-a-running-session) |
| **Hand work to another account** | Ask the agent to save `.session-composer/handoff.md`, pick another account, leave the task empty and click **Open in Warp**. | [Step 8](warp/README.md#step-8-hand-a-task-to-another-account) |
| **As many accounts as you need** | **+ Manage accounts** → add, for example, Claude Studio. **Copy login** / **Copy logout** copy the sign-in and sign-out commands to run in Warp. | [Step 11](warp/README.md#step-11-add-sign-out-or-hide-accounts) |
| **Live HUDs** | Each pane shows its account badge, model, branch, context and plan limits, which turn yellow at 50% and red at 80%. | [Step 10](warp/README.md#step-10-read-the-huds) |
| **Launch from a shortcut** | `session-composer --team "$PWD"` opens the project's last team without opening Composer. | [Step 9](warp/README.md#step-9-bigger-teams-and-other-layouts) |
| **Clean uninstall** | `./uninstall-linux.sh --dry-run` shows what will go. Sign-ins, chats and project files stay. | [Step 12](warp/README.md#step-12-update-or-uninstall) |

<p align="center">
  <img src="docs/screenshots/linux-open-sessions.png" alt="Composer showing two agents open in example-api and the Copy split command hint" width="49%" align="top">
  <img src="docs/screenshots/linux-team-three.png" alt="Team editor with a three-pane layout: Claude Personal left, Codex Personal and Codex Work on the right" width="49%" align="top">
</p>
<p align="center">
  <img src="docs/screenshots/linux-account-manager.png" alt="Account manager with four default profiles plus Claude Studio and Codex Research" width="49%" align="top">
  <img src="docs/screenshots/linux-model-picker.png" alt="Claude model choices" width="49%" align="top">
</p>

Only use one provider, or already have profile folders? See [Advanced setup](warp/INSTALL.md). Something not working? See [Troubleshooting](warp/README.md#troubleshooting).

---

## macOS with cmux

A one-command setup for running **Claude Code and Codex side by side in [cmux](https://www.cmux.dev/)**,
with up to **two Claude and two Codex accounts**, a native **Session Composer** to start them,
and a rich **Claude Code HUD**.

**[Website](https://ashkanrmk.github.io/my-multi-agent-setup/)** · If it helps you, please ⭐ **star the repo**. It helps others find it.

<p align="center">
  <img src="docs/screenshots/cmux-claude-codex.png" alt="Claude Code and Codex side by side in cmux" width="100%">
</p>

### Quick start

```sh
git clone https://github.com/ashkanRmk/my-multi-agent-setup.git ~/my-multi-agent-setup
~/my-multi-agent-setup/install.sh
```

Press **Enter** at every question to get the default setup: Claude 5X, Claude 10X and Codex.
Then quit and reopen cmux, press **⌘N**, and start your first session.

The installer adds whatever is missing: Command Line Tools, Homebrew, cmux, Claude Code, Codex
and the JetBrains Mono font. It also backs up every file it changes.

### Features

#### Session Composer: start any agent with one shortcut

Press **⌘N** (or click an account in the toolbar). Pick a project, an account, a model and an
effort level, and optionally type a first prompt. Then press **⌘↩**. The agent starts in a new
cmux workspace in that folder.

<p align="center">
  <img src="docs/screenshots/composer-home.png" alt="Session Composer" width="49%">
  <img src="docs/screenshots/composer-ready.png" alt="Composer with a prompt, Claude 10X, Opus 5.5, High effort" width="49%">
</p>

- **Every account in one menu.** Each account has its own colour and icon. Press **⌘1–⌘4** to switch.
- **Real model lists.** Claude shows its official model aliases, and Codex models are read live
  from your own Codex install.
- **Effort levels** from Low to Max, with a warning on the levels that use more of your plan.
- **Project picker.** It has favourites, recent projects, search and a git badge, and it never
  scans your disk.
- **It remembers your choices.** Model and effort are saved per account and per project, but
  your prompts are never stored.

<p align="center">
  <img src="docs/screenshots/composer-accounts.png" alt="Agent and account picker" width="49%">
  <img src="docs/screenshots/composer-projects.png" alt="Project picker with favourites and recents" width="49%">
</p>
<p align="center">
  <img src="docs/screenshots/composer-claude-models.png" alt="Claude models" width="49%">
  <img src="docs/screenshots/composer-effort.png" alt="Reasoning effort" width="49%">
</p>
<p align="center">
  <img src="docs/screenshots/composer-codex-models.png" alt="Codex models loaded from your Codex install" width="49%">
  <img src="docs/screenshots/composer-codex-work.png" alt="Second Codex account" width="49%">
</p>

#### Every agent in its own workspace

Each session opens in its own cmux workspace, named after the project and account (for example
`acme-api · Claude 5X`). The sidebar shows all of them at once, and you can split any
workspace to run Claude and Codex next to each other.

<p align="center">
  <img src="docs/screenshots/cmux-claude-session.png" alt="Claude Code session in cmux" width="49%">
  <img src="docs/screenshots/cmux-codex-session.png" alt="Codex session in cmux" width="49%">
</p>

#### Two Claude accounts and two Codex accounts

Keep personal and work subscriptions apart, with no logging in and out. Each account has its own
config folder, so its sessions, history and settings stay separate:

| Account | Default label | Config folder | Toolbar shortcut |
|---|---|---|---|
| Claude 1 | Claude 5X, Personal | `~/.claude` | ⌥⌘1 |
| Claude 2 | Claude 10X, Work | `~/.claude-work` | ⌥⌘2 |
| Codex 1 | Codex | `~/.codex` | ⌃⌥⌘X |
| Codex 2 | Codex Work | `~/.codex-work` | ⌃⌥⌘Z |

You choose how many you want (1–2 Claude, 0–2 Codex) and what to call them. Labels are just
names that help you tell accounts apart.

#### Claude Code HUD

A three-row status line that shows what you need at a glance:

<p align="center">
  <img src="docs/screenshots/hud.png" alt="Claude Code HUD" width="100%">
</p>

- **Row 1:** model, effort, the account badge (in that account's colour), folder and git branch.
- **Row 2:** context bar, tokens used, **room left before auto-compact**, and your 5-hour and
  7-day plan limits with reset times.
- **Row 3:** prompt cache hit rate and how long it stays warm, plus session time and cost.

It adapts to narrow panes, and the account badge follows the account each session runs under.

#### The cmux look

- A dark Catppuccin Mocha theme with a purple accent, a custom workspace sidebar, and tuned
  pane borders and fonts.
- JetBrains Mono with roomy spacing, plus the *Cmux Indigo* terminal colours.
- A toolbar with one tinted icon per account, plus terminal, Gemini, browser and split buttons.

### Use cases

- **Personal and work, side by side.** Your work repo runs on the work plan in one workspace
  while a side project uses your personal plan in another.
- **Claude and Codex on the same problem.** Start both in the same project and compare their
  approaches.
- **Spread the load across plans.** The HUD shows how close each account is to its 5-hour and
  7-day limits, so you know when to switch.
- **Jump between projects quickly.** ⌘N, pick a recent project, ⌘↩. Each project gets its own
  workspace, already in the right folder.
- **A new Mac in five minutes.** Clone, install and sign in.

### Shortcuts

| Keys | Action |
|---|---|
| ⌘N | New session (Session Composer) |
| ⌘↩ | Start the session |
| ⌘1–⌘4 | Switch account in the composer |
| ⇧⌘M / ⇧⌘E | Model / effort menu |
| ⌘O / ⌘F | Browse for a folder / search projects |
| ⌥⌘1, ⌥⌘2 | Start Claude instantly (account 1 / 2) |
| ⌃⌥⌘X, ⌃⌥⌘Z | Start Codex instantly (account 1 / 2) |

### Signing in

The kit never touches logins or tokens. Each account signs in the normal way the first time you
use it:

- **Claude:** click the account's toolbar icon and log in when Claude Code asks.
- **Codex:** run `codex login`, or `CODEX_HOME=~/.codex-work codex login` for the second account.

The installer prints the exact commands at the end.

### Installer options

```sh
./install.sh                # guided (Enter = default)
./install.sh --yes          # no questions, default accounts
./install.sh --reconfigure  # change your accounts later
./install.sh --home /tmp/x  # dry run: write the config files into /tmp/x only
./uninstall.sh              # put everything back the way it was
```

Re-running the installer is safe: it keeps your accounts and makes a fresh backup. Backups are
saved in `~/.config/cmux-kit/backups/`.

**What it changes:** the cmux config, icons, sidebar and appearance settings, the Ghostty config
and theme, `~/.claude/statusline.sh`, and the `statusLine` entry in each Claude account's
`settings.json`. It also installs `Session Composer.app` in `~/Applications`.

**What it never touches:** logins, tokens, Keychain items, `.claude.json`, plugins,
permissions, hooks and memory files. It doesn't modify cmux itself either: everything goes
through cmux's documented config and CLI.

### Requirements

- macOS 15 or later
- Everything else is installed for you. The Gemini and Antigravity toolbar buttons only work
  if you install those CLIs yourself.

### Project layout

```
install.sh / uninstall.sh
config/presets.json          account defaults (labels, colours, folders, shortcuts)
lib/generate-cmux-json.jq    builds cmux.json from your accounts
cmux/                        base UI settings, preferences, icons, sidebar, theme
ghostty/                     terminal config + Cmux Indigo theme
claude/statusline.sh         the HUD
templates/                   tinted toolbar icon templates
composer/                    Session Composer (Swift, no dependencies)
```

Your accounts are saved in `~/.config/cmux-kit/accounts.json`. Edit it and re-run
`./install.sh` to change labels, colours or folders.

## License

[MIT](LICENSE). Claude, Codex, OpenAI, Gemini and cmux are trademarks of their respective
owners, and their logos are included only to label the toolbar buttons. This project is not
affiliated with any of them.
