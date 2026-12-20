# Session Composer for Linux and Warp: step-by-step guide

Session Composer is a small desktop app. Pick a project folder and one or more accounts, and it opens Claude Code and Codex in Warp, each in its own pane with its own sign-in.

**First time?** Do steps 1–5 in order. It takes about ten minutes. Every later step is a feature you can use when you need it.

**Already installed?** Run `session-composer`, pick your project, then click **Launch team** or **Open in Warp**.

| Get started | Everyday use | Look after it |
| --- | --- | --- |
| [1. Check your computer](#step-1-check-your-computer) | [6. Work with two agents](#step-6-work-with-two-agents) | [11. Add, sign out or hide accounts](#step-11-add-sign-out-or-hide-accounts) |
| [2. Install](#step-2-install) | [7. Add an agent to a running session](#step-7-add-an-agent-to-a-running-session) | [12. Update or uninstall](#step-12-update-or-uninstall) |
| [3. Sign in](#step-3-sign-in) | [8. Hand a task to another account](#step-8-hand-a-task-to-another-account) | [Shortcuts](#shortcuts) |
| [4. Add your project](#step-4-add-your-project) | [9. Bigger teams and other layouts](#step-9-bigger-teams-and-other-layouts) | [Troubleshooting](#troubleshooting) |
| [5. Launch your first team](#step-5-launch-your-first-team) | [10. Read the HUDs](#step-10-read-the-huds) | [Advanced setup](INSTALL.md) |

**Words used in this guide**

- **Account** (or **profile**): one sign-in to Claude Code or Codex. Each has its own folder, such as `~/.claude-personal`, and its own command, such as `claude-personal`. "Personal" and "Work" are just names.
- **Project**: a folder with your code in it.
- **Team**: a saved set of accounts and a layout for one project, such as Claude on the left and Codex on the right.

<a name="install"></a><a name="step-1-install"></a>

## Step 1. Check your computer

1. Install **Warp** (the Stable version). Open it and finish its welcome screens until you see a normal terminal prompt. You can skip Warp sign-in.
2. Install the tools you will use: **Git, Python 3.11 or newer, uv, jq, xdg-utils**, and **Claude Code**, **Codex**, or both.
3. In Warp, paste this check and press Enter.

   ```bash
   python3 --version
   for tool in git bash uv xdg-open xdg-mime jq claude codex; do
     command -v "$tool" || echo "Missing: $tool"
   done
   xdg-mime query default x-scheme-handler/warp
   ```

4. Read the output.
   - The first line should show Python 3.11 or newer.
   - There should be no `Missing:` lines, except for a provider you don't use.
   - The last line should name a Warp desktop file, such as `dev.warp.Warp.desktop`. If it is empty, open Warp once more and finish its welcome screens.

## Step 2. Install

1. In Warp, go to the folder where you want to keep the repository, for example `cd ~/projects`.
2. Run this command once.

   ```bash
   git clone https://github.com/ashkanRmk/my-multi-agent-setup.git && ./my-multi-agent-setup/install-linux.sh
   ```

3. Wait for `Installed. Next steps:`. The installer prints the sign-in commands for step 3.

What the installer did:

- Installed the **Session Composer** app, with a menu entry.
- Created four accounts: Claude Personal, Claude Work, Codex Personal and Codex Work. Each has a folder in your home folder and a command in `~/.local/bin`.
- Added the **Multi-Agent Indigo** Warp theme and the HUDs (status lines) for each account.

It does not sign you in, and it does not touch your existing `~/.claude` or `~/.codex` folders.

**Only use Claude or only Codex?** Install just those accounts. **Already have profile folders somewhere else?** Point the installer at them. Both are covered in [Advanced setup](INSTALL.md#install-with-your-profiles).

<a name="sign-in"></a><a name="step-2-sign-in"></a>

## Step 3. Sign in

Sign in to each account you plan to use, one at a time. For the two-agent example in step 5, you need Claude Personal and Codex Personal.

1. Run this in Warp and finish the sign-in in your browser.

   ```bash
   claude-personal login
   ```

2. Back in Warp, run this and finish that sign-in too.

   ```bash
   codex-personal login
   ```

3. Check that each one worked.

   ```bash
   claude-personal auth status
   ```

   ```bash
   codex-personal login status
   ```

Check the email address in the browser each time, so the right account goes into the right profile. You can sign in to the Work accounts later, or never.

| Account | Sign in | Check | Sign out |
| --- | --- | --- | --- |
| Claude Personal | `claude-personal login` | `claude-personal auth status` | `claude-personal logout` |
| Claude Work | `claude-work login` | `claude-work auth status` | `claude-work logout` |
| Codex Personal | `codex-personal login` | `codex-personal login status` | `codex-personal logout` |
| Codex Work | `codex-work login` | `codex-work login status` | `codex-work logout` |

Anything else you type after the command goes straight to Claude Code or Codex. For example, `claude-work -- "login"` sends the word "login" as a prompt.

<a name="open-a-project"></a><a name="step-3-open-a-project"></a>

## Step 4. Add your project

1. Open **Session Composer** from your applications menu, or run:

   ```bash
   session-composer
   ```

2. Click **+ Add project** and choose your project's main folder (usually the one that contains `.git`).
3. Check the path under the project name.
4. Optional: click **☆** to pin the project to the top. **×** only removes it from the list. Your files stay.

![Session Composer with projects on the left, a saved team, four account cards, a task and Open in Warp](../docs/screenshots/linux-composer.png)

Press **Ctrl+F** to search your projects, and **Ctrl+Shift+A** to pick an account from a list.

<p align="center">
  <img src="../docs/screenshots/linux-project-picker.png" alt="Project search, favorites and Add project" width="49%" align="top">
  <img src="../docs/screenshots/linux-account-picker.png" alt="Account picker with Claude Work selected" width="49%" align="top">
</p>

### Try one agent first

1. Click an account card, for example **Claude Personal**.
2. Type a task in the box, for example:

   > Explain how this project starts and where its tests live. Do not edit files or run tests.

3. Click **Open in Warp** (or press **Ctrl+Enter**).
4. Warp opens a new tab named after the project and account, and the agent starts on your task.

If an agent asks whether you trust the folder, say yes only if you recognize it.

The two menus beside **Open in Warp** choose the model and reasoning effort for this session. Composer remembers your choice for each account and project.

<p align="center">
  <img src="../docs/screenshots/linux-model-picker.png" alt="Claude model choices" width="49%" align="top">
  <img src="../docs/screenshots/linux-effort-picker.png" alt="Reasoning effort options" width="49%" align="top">
</p>

<a name="step-4-launch-a-project-team"></a><a name="launch-a-project-team"></a>

## Step 5. Launch your first team

A team opens several agents in one Warp tab with a single click.

1. In Composer, select your project.
2. Click **+ New team** (above the account cards).
3. Name it **Personal** and choose **Side by side**.
4. Put **Claude Personal** on the left and **Codex Personal** on the right.
5. Click **Save team**, then **Launch team**.

![Composer with a saved team dropdown, New team, Edit and Launch team](../docs/screenshots/linux-project-team.png)

Warp opens one tab with both agents already started in your project folder. Each pane shows its account badge in the HUD at the bottom.

6. Click into each pane and give that agent its own task. Here Claude explains a function while Codex suggests a test for it:

![Claude Personal explains is_active on the left while Codex Personal suggests an exact-expiry test on the right, each with its HUD](../docs/screenshots/linux-warp-huds.png)

**Next time:** select the project and click **Launch team**. Composer remembers the last team you used for each project. To change the team, select it and click **Edit**.

<a name="work-side-by-side"></a>

## Step 6. Work with two agents

Both agents work on the **same files and Git branch**. Their **conversations are separate**: one agent sees the other's edits when it reads the file, but not the reasons behind them.

A good first split, for any project you are allowed to share with both providers:

| Pane | Task |
| --- | --- |
| Claude | "Explain how session expiry works. Find one boundary case. Do not edit files." |
| Codex | "Find the tests for session expiry. Suggest a test for the exact expiry time. Do not edit files." |

When you want changes:

- Let **one** agent make the change, and ask the other to review the diff.
- Don't let both agents edit the same file at once.
- Don't switch branches while an agent is working.

## Step 7. Add an agent to a running session

Say you started with Codex Personal, and halfway through you want Claude Work to help.

1. Open Session Composer and select the same project. Accounts already running there show **● open**, and the project shows how many are open.
2. Click the account you want to add, for example **Claude Work**.
3. Click **Copy split command**.
4. In Warp, click the pane that is already running, press **Ctrl+Shift+D** to split it, then paste the command into the new pane and press Enter.

Claude Work starts next to Codex in the same tab and reads the project's handoff note first ([step 8](#step-8-hand-a-task-to-another-account)). To give it more context, ask Codex to update that note before you split.

Prefer a separate tab? Type a task and click **Open in Warp** instead.

![Composer with Claude Work and Codex Personal marked open, Codex Work selected and the Copy split command hint](../docs/screenshots/linux-open-sessions.png)

**To stop using an account in this project:** type `/exit` in its pane, or close the pane. That's all. (**Remove** in Manage accounts is something else: it hides the account in every project, see [step 11](#step-11-add-sign-out-or-hide-accounts).)

<a name="switch-accounts"></a>

## Step 8. Hand a task to another account

Use this when an account hits its usage limit, or you want a different one to finish the job.

1. Ask the current agent: "Save the goal, changes, checks, blockers and next step in `.session-composer/handoff.md`. Leave out secrets and private conversation history."
2. Read the note when it's done.
3. In Composer, select the same project and a **different** account card.
4. Leave the task box **empty** and click **Open in Warp**. The new agent reads the note and continues.

Good to know:

- Composer creates the `.session-composer` folder, and a `.gitignore` for it, the first time you open a single session.
- The note only has what was last saved. Ask the agent to update it before you switch.
- **Launch team** doesn't send the note. If you need it, ask an agent in the team to read it.

## Step 9. Bigger teams and other layouts

A team can have up to four agents. There are five layouts: **single pane**, **side by side**, **stacked**, **three panes** (one big pane on the left) and a **2 × 2 grid**.

To add a four-agent team next to your Personal team:

1. Click **+ New team**, name it **Full Team** and choose **2 × 2 grid**.
2. Put a different account in each position. For example:

   | | Left | Right |
   | --- | --- | --- |
   | Top | Claude Personal | Claude Work |
   | Bottom | Codex Personal | Codex Work |

3. Click **Save team**, then **Launch team**.

![Full Team editor with each account in its assigned grid position](../docs/screenshots/linux-team-editor.png)

Each project keeps its own teams. Pick one from the team dropdown. **Edit** renames a team, changes its layout or removes it. Removing a team never touches your accounts or files.

![Team editor with a three-pane layout: Claude Personal left, Codex Personal upper right, Codex Work lower right](../docs/screenshots/linux-team-three.png)

**Launch a team without opening Composer.** From your project's folder, launch the last team you used:

```bash
session-composer --team "$PWD"
```

Or launch a team by name:

```bash
session-composer --team "$PWD" --team-name "Full Team"
```

For a desktop shortcut, replace `"$PWD"` with the full path to the project.

<a name="read-the-huds"></a>

## Step 10. Read the HUDs

Every pane has a status line (HUD) at the bottom. The coloured badge tells you which account is running there.

![Claude HUD](../docs/screenshots/linux-hud-claude.png)

| Claude row | Shows |
| --- | --- |
| 1 | Model, effort, account badge, folder and Git branch |
| 2 | Context used, tokens out of your context window (the auto-compact window when one is on), room left before auto-compact, and how much of your 5-hour and 7-day limits you've used, with reset times |
| 3 | Cache hit rate, how long the cache stays warm, session time and estimated cost |

![Codex HUD](../docs/screenshots/linux-hud-codex.png)

| Codex row | Shows |
| --- | --- |
| 1 | Model, effort and account badge on the left; folder and Git branch on the right |
| 2 | Context used, and how much of your 5-hour and 7-day limits you've used, with reset times |

The Codex HUD uses the same layout and colours as the Claude HUD. The line under it, "← for agents · ? for shortcuts", is Codex's own hint and Codex has no setting to hide it. It goes away while you type. The **Use agent** bar at the very bottom is Warp's: click **Don't show again** to remove it.

Limit numbers turn yellow at 50% used and red at 80%.

No Codex HUD? In Codex, type `/statusline`, choose **Choose a status line provider**, then pick **Multi-Agent Indigo**.

<a name="add-or-remove-accounts"></a>

## Step 11. Add, sign out or hide accounts

In Composer, click **+ Manage accounts**.

![Account manager with four default profiles plus Claude Studio and Codex Research](../docs/screenshots/linux-account-manager.png)

**Add an account**, for example a second Claude account called Studio:

1. Choose **Claude** or **Codex** and type a name, such as **Studio** (up to 24 letters, numbers, spaces or hyphens).
2. Click **+ Add account**. This creates the folder `~/.claude-studio` and the command `claude-studio`.
3. Click **Copy login** on the new row. Paste it into a Warp tab, press Enter and finish the browser sign-in.
4. Click **Done**. The new card now appears in every project.

The buttons on each row:

| Button | What it does |
| --- | --- |
| **Copy login** | Copies the sign-in command, such as `claude-studio login`. Paste it into a Warp tab and run it. Sign-in opens your browser, which is why Composer copies the command instead of running it. |
| **Copy logout** | Copies the sign-out command, such as `claude-studio logout`. Run it in Warp to sign that account out. Other accounts stay signed in. |
| **Remove** | Hides the card in every project. The account's sign-in, files, command and running sessions all stay. At least one card must stay visible. |
| **Restore** | Shows a hidden card again. |

The Claude Code or Codex program must already be installed before you add an account for it.

<a name="update-or-uninstall"></a>

## Step 12. Update or uninstall

**Update:** in your checkout, get the latest code and run the installer again.

```bash
git pull && ./install-linux.sh
```

If you installed only some accounts, run the installer with the same `--account` options as before.

**Uninstall:** close Composer, then see what would be removed:

```bash
./uninstall-linux.sh --dry-run
```

Then remove it:

```bash
./uninstall-linux.sh
```

Your sign-ins, chat history, preferences and project files stay. Files you edited yourself are kept too.

## Shortcuts

| In Composer | Action |
| --- | --- |
| **Ctrl+Enter** | Open the selected account in Warp |
| **Ctrl+1** to **Ctrl+4** | Select the first to fourth account card |
| **Ctrl+O** | Add a project |
| **Ctrl+F** | Search projects |
| **Ctrl+Shift+A** | Choose an account |
| **Ctrl+Shift+M** / **Ctrl+Shift+E** | Choose model / reasoning effort |
| **Esc** | Close a menu, or close Composer |

| In Warp | Action |
| --- | --- |
| **Ctrl+Shift+D** | Split the pane to the right |
| **Ctrl+Shift+E** | Split the pane down |

## Troubleshooting

| Problem | What to do |
| --- | --- |
| `session-composer` or `claude-personal` is "command not found" | Try `~/.local/bin/session-composer`. If that works, add `~/.local/bin` to your PATH and open a new Warp tab. |
| The clone folder already exists | Go into it and follow [step 12](#step-12-update-or-uninstall) to update. |
| Warp opens but no tab appears | Finish Warp's welcome screens, then try again. Check that `xdg-mime query default x-scheme-handler/warp` prints a Warp desktop file. |
| **Launch team** is greyed out | Select a project and save a team first. If a team account is hidden, restore it or click **Edit** and choose another account. |
| A pane uses the wrong account | Check it with the [status command](#step-3-sign-in). Sign out of that account and sign in again with the right browser account. |
| HUD icons look like boxes, or the HUD is missing | Follow [theme, font and HUD setup](INSTALL.md#the-warp-look). |

[Advanced setup](INSTALL.md) · [Back to the repository](../README.md)
