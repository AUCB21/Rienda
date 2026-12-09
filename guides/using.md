# Using Rienda

## Pick where it works

Every chat works either **in a project** or **with no project**.

```mermaid
flowchart LR
    C["New chat"] --> Q{"Project picked?"}
    Q -- yes --> P["Works in C:\Projects\&lt;name&gt;<br>edits files in place · asks first · undoable"]
    Q -- no --> T["Works in its own temp folder<br>%TEMP%\Rienda\&lt;chat id&gt;<br>no asking · deleted with the chat"]
```

- **A project** is a folder in `C:\Projects`. Pick one under the message box, or create one with **New project** in the sidebar.
- **No project** is for quick questions, research and scratch files. Files the agent makes there are deleted when you delete the chat.

## Asking

| Do this | To |
|---|---|
| Type `@` | tag a file of the project, so the agent reads it |
| Type `/` | see the commands: `/compact`, `/clear` |
| Drop a text file on the chat | attach it |
| Type while it runs, then Enter | steer the run with a new instruction |
| Press the stop button | stop the run |

| Command | Does |
|---|---|
| `/compact` | summarizes older turns to free context (needs the model) |
| `/clear` | deletes this chat's turns and starts over; works with no model, and during a run it waits for the run to end |

## Approving

Rienda asks before anything risky. Each question offers only the choices that make sense:

```mermaid
flowchart TD
    A["The agent wants to…"] --> W["write or delete<br>in a project"]
    A --> X["run a command"]
    A --> S["read a secret-looking file<br>(.env, keys)"]
    W --> W1["Allow once · Always allow writing in &lt;project&gt; · Deny"]
    X --> X1["Allow once · Always allow &lt;command&gt; · in every project ·<br>all commands in &lt;project&gt; · Deny"]
    S --> S1["Allow once · Deny"]
```

- **Always** choices are saved in `etc/permissions.json`. Edit or remove them in **Settings → Permissions**.
- **All commands in a project** (trust) pauses itself in a chat that has read web content, so a web page can't run commands through the agent.
- Rienda never lets the agent change its own code, settings, permissions or memory files.

## Undoing

Before the first change to a project in a run, Rienda saves a checkpoint (a git commit on a private ref, or a snapshot repo for folders without git). Each answer that changed files shows a **restore** button: press it, confirm, and the project's files go back to how they were before that run.

```mermaid
flowchart LR
    A["your files"] -->|checkpoint| B["run edits files"] --> C["answer"]
    C -->|restore| A
```

## Panels and shortcuts

| Shortcut | Opens |
|---|---|
| `Ctrl+K` | the command palette |
| `/` (outside a text box) | chat search in the sidebar |
| `Ctrl+L` | the message box |

- **Left:** chats and projects.
- **Right:** three tabs. **Run** shows the current run's steps, **Files** the workspace's files and diffs, and **Machine** GPU use, VRAM, the model log and a warning if the model spills into system RAM.
- **Settings:** model and mode, providers and keys, search, permissions, agent limits.

## Where things live

| Path | What |
|---|---|
| `etc/agent.db` | chats, runs and the memory index (SQLite) |
| `etc/settings.json` | everything changed in Settings |
| `etc/permissions.json` | your "Always" approvals |
| `etc/memory.md` | facts the agent remembers across chats, one per line; edit freely |
| `etc/agent.log`, `etc/llama.log`, `etc/embed.log` | logs: backend, model server, embedder |
| `%APPDATA%\Rienda\.env` | API keys and the LAN URL |
| `%TEMP%\Rienda\<chat id>` | a no-project chat's files |
| `llama/slots/` | saved prompt caches (newest 5 kept) |

`etc/` and `llama/` are ignored by git: back up `etc/` to keep your chats and memory.

## Updating

```bash
cd /c/Projects/Rienda
git pull
./run.sh
```

`run.sh` reinstalls and rebuilds only what changed.
