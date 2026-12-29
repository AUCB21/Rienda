<div align="center">

<img src="web/public/icon.png" width="88" alt="Rienda">

# Rienda

**A private coding and research agent for Windows, built for small local models.**

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white)
![GPU](https://img.shields.io/badge/GPU-6%20GB%20VRAM-76B900?logo=nvidia&logoColor=white)
![Model](https://img.shields.io/badge/model-Qwen4--35B--A3B-6E56CF)
![Modes](https://img.shields.io/badge/modes-Local%20%7C%20LAN%20%7C%20Remote-2F6FEB)
![License](https://img.shields.io/badge/license-MIT-3FB950)

[Quick start](#quick-start) · [Set up with an AI agent](#set-up-with-an-ai-agent) · [Model setup](#model-setup) · [Usage](#usage) · [Scripts](#scripts) · [Troubleshooting](#troubleshooting)

</div>

![Rienda after a run: the steps it took, the diff it made, and the context it used](assets/screenshots/chat.png)

Rienda reads, edits and runs code in your projects, searches the web and drives a browser. Changes to a project need your approval, and any run can be undone. It runs Qwen4-35B-A3B on a 6 GB GPU, and also works with a model on your network or a cloud API.

## Features

- **Three model modes.** Local runs a model on your PC with [Strata](https://github.com/Niko1221/Strata) or [llama.cpp](https://github.com/ggml-org/llama.cpp). LAN uses any OpenAI-compatible server on your network. Remote calls Gemini, OpenAI or any OpenAI-compatible provider.
- **Approvals.** Project writes, shell commands and reads of secret files need your approval.
- **Undo.** Every run that edits a project is checkpointed first and can be reverted.
- **Web search.** A local SearXNG instance in Docker, with no API key, plus a headless browser.
- **Memory.** Past chats are indexed by a CPU-only embedding model, so search across chats costs no VRAM.
- **Clean shutdown.** Closing the window stops every process Rienda started.

## Tested on

| Component | Specification |
|---|---|
| GPU | NVIDIA GeForce GTX 1660 Super, 6 GB |
| CPU | AMD Ryzen 5 5600 |
| RAM | 32 GB |
| OS | Windows 10 Pro 22H2 |
| Model | Qwen4-35B-A3B (IQ4_XS) on Strata, 128K context |
| Speed | About 35 tokens/s decoding |

For other PCs, see [Which option to choose](#which-option-to-choose).

## Quick start

**1. Install the prerequisites.**

```powershell
winget install Git.Git Python.Python.3.14 OpenJS.NodeJS
winget install Microsoft.PowerShell --version 7.6.11.0 --installer-type wix
```

Then open a new terminal, so it finds the new programs.

| Requirement | Purpose |
|---|---|
| Git for Windows | Git Bash runs `run.sh` and the model scripts |
| PowerShell 7, MSI version | Runs the agent's commands. The Microsoft Store version, which `winget` installs by default, does not work with Rienda |
| Python 3.12 or later | Backend |
| Node.js 22 or later | UI build and the headless browser |
| Microsoft Edge | App window (included with Windows) |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | Web search only, optional |

**2. Clone and start** from Git Bash:

```bash
mkdir -p /c/Projects && cd /c/Projects
git clone https://github.com/AUCB21/Rienda.git
cd Rienda
./run.sh
```

The first start installs dependencies and builds the UI, which takes a few minutes. Rienda then opens in its own window at `http://127.0.0.1:8000`.

**3. Choose a model** in **Settings → Model**, as described in [Model setup](#model-setup).

## Set up with an AI agent

New to local models? A coding agent such as Claude Code or Antigravity can do the setup with you. Open it in the folder where you want Rienda and paste:

```text
Help me install and run Rienda on this PC: https://github.com/AUCB21/Rienda
I know nothing about LLMs. Read the README first and follow "Set up with an AI agent".
Check my hardware, recommend one option and explain why in plain words.
Ask me before you install or download anything.
```

**Steps for the agent**

1. **Check the PC.** Rienda needs Windows 10 or 11. In PowerShell:

   ```powershell
   Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv   # NVIDIA only; for other cards, look up the VRAM by name
   [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)   # RAM, GB
   Get-PSDrive -PSProvider FileSystem | Select-Object Name, @{n="FreeGB";e={[math]::Round($_.Free/1GB)}}
   ```

2. **Recommend a mode** with [Which option to choose](#which-option-to-choose). Give one recommendation, the reason, the download size and what leaves the PC. Wait for the user's choice.
3. **Install** the prerequisites and Rienda with [Quick start](#quick-start). `run.sh` stays in the foreground until the app window closes, so run it in the background or let the user start it.
4. **Set up the model.** Remote: the user creates the key and pastes it in **Settings → Providers**; never ask for it in the chat. Local: follow [Strata](#strata). The user runs its PowerShell commands in their own window, because an agent inside a desktop app may install Strata where Rienda cannot see it. Then write `start.sh`.
5. **Verify.** The user starts the model in **Settings → Model** and sends a message. In Local mode, `http://127.0.0.1:9931/health` answers once the model has loaded. If something fails, read `etc/agent.log` and `etc/llama.log`, then [Troubleshooting](#troubleshooting).
6. **Hand over.** Tell the user how to start Rienda, which model runs and why, and how to change it.

## How it works

```mermaid
flowchart LR
    subgraph PC["Your PC"]
        UI["Rienda window"] <--> BE["Backend<br>127.0.0.1:8000"]
        BE --> P[("Your projects")]
        BE --> SX["SearXNG<br>:8888"]
        BE --> BR["Headless browser"]
        BE --> EM["Embedder<br>CPU, :9932"]
    end
    BE -- Local --> LS["Strata or llama.cpp<br>GPU, :9931"]
    BE -- LAN --> LAN["OpenAI-compatible<br>server"]
    BE -- Remote --> G["Gemini, OpenAI or<br>compatible API"]
```

Search, the browser and memory run on your PC in every mode. In Local mode, prompts and code stay on your PC; web searches and browsed pages still use the internet. API keys are stored in `%APPDATA%\Rienda\.env`, outside every project, and are never passed to commands, logs or the UI.

## Model setup

Only one mode is active at a time. Select it in **Settings → Model**.

![Settings, Model page](assets/screenshots/settings-model.png)

### Which option to choose

| Your PC | Choose | Why |
|---|---|---|
| No dedicated GPU, less than 6 GB of VRAM, or less than 30 GB of RAM and VRAM combined | **Remote** with Gemini | Nothing to download, and larger models than a PC can run. Prompts and code go to the provider |
| GPU with 6 GB of VRAM or more, and 30 GB or more combined | **Local** with Qwen4-35B-A3B | Private, no usage cost, works on projects offline. Needs a large download and is slower than a cloud model |
| Another computer already serves a model | **LAN** | Uses that computer's GPU |

If in doubt, start with Remote: it takes minutes, and you can switch to Local later without losing chats.

**Why Qwen4-35B-A3B.** It is a mixture-of-experts model: it has 35 billion parameters but uses about 3 billion for each token. The parts that do not fit in the GPU can stay in RAM and it still runs at a usable speed, so a 6 GB card can run a model far larger than its memory. It was also trained for coding and tool use, which is what Rienda asks of it.

**Which size.** The model comes in several compressed sizes (quantizations). A larger one is more accurate and needs more memory. Add your RAM and VRAM:

| RAM + VRAM | Size | Download | Free disk space |
|---|---|---|---|
| 30 to 35 GB | `UD-IQ3_XXS` | 30 GB | 55 GB |
| 36 to 47 GB | `UD-IQ4_XS` (recommended) | 34 GB | 65 GB |
| 48 GB or more | `UD-Q4_K_XL` | 38 GB | 70 GB |

Keep the model on an SSD: part of it is read from disk while it runs.

### Local

Rienda starts and stops a model through its launcher, a `start.sh` script in the model's own folder. Two engines can run the model:

| Engine | Use it for |
|---|---|
| [Strata](https://github.com/Niko1221/Strata) | Qwen4-35B-A3B. Faster when the model is larger than your VRAM, and it configures itself. Start here |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Other GGUF models, or a GPU that Strata does not support |

#### Strata

Needs an NVIDIA GTX 10 series card or later, or an AMD RX 6000 or later.

**1. Install Strata.** In your own PowerShell window:

```powershell
irm -TimeoutSec 120 https://github.com/Niko1221/Strata/releases/latest/download/install.ps1 | iex
```

**2. Download and prepare the model.** Open a new PowerShell window. Replace `UD-IQ4_XS` if you chose another size:

```powershell
strata launch --family qwen4-35b-a3b --model UD-IQ4_XS --context 128k --vision off --parallel 1 --port 9931 --save-preset rienda --yes --no-tui
```

It downloads the engine and the model, picks the settings for your PC, saves them as `rienda` and starts the model. Add `--plan` to only see what it would do, or `--data-dir D:\Strata` to store the model on another drive. Always pass `--model`: without it, Strata picks a different one.

**3. Stop it**, so that Rienda can start it:

```powershell
strata launch --stop
```

**4. Create `strata/modelos/qwen4-35b-a3b/start.sh`** in the Rienda folder, with LF line endings:

```bash
#!/usr/bin/env bash
set -euo pipefail
export PATH="/usr/bin:/bin:$PATH"
exec "$LOCALAPPDATA/Strata/terminal/current/bin/strata.cmd" serve \
  --profile launch-rienda --host 127.0.0.1 --port 9931
```

`launch-rienda` is the preset saved in step 2. No other configuration is needed.

**5. Start it** from **Settings → Model**, or from the model picker in the message box. The PC can respond slowly while the model loads.

To change the size or the context, repeat steps 2 and 3. The launcher stays the same.

#### llama.cpp

**1. Install it.** From its [releases](https://github.com/ggml-org/llama.cpp/releases), open a recent build (`b` and a number) that lists Windows files, and extract into `llama/bin/`:

| GPU | Files |
|---|---|
| NVIDIA RTX or GTX 16, driver 580 or later | `llama-<build>-bin-win-cuda-13.x-x64.zip` and `cudart-llama-bin-win-cuda-13.x-x64.zip` |
| NVIDIA GTX 10, or an older driver | The same two files with `cuda-12.4` |
| AMD or Intel | `llama-<build>-bin-win-vulkan-x64.zip` |

`llama/bin/llama-server.exe --list-devices` must list your GPU.

**2. Download the model.** In Git Bash, from the Rienda folder. Run it again to resume an interrupted download.

```bash
Q=UD-IQ4_XS
for n in 1 2; do
  f=Qwen4-35B-A3B-$Q-0000$n-of-00002.gguf
  curl -L -C - --create-dirs -o strata/modelos/qwen4-35b-a3b-llama/$f \
    https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/$Q/$f
done
```

**3. Create `strata/modelos/qwen4-35b-a3b-llama/start.sh`**, with LF line endings:

```bash
#!/usr/bin/env bash
set -euo pipefail
export PATH="/usr/bin:/bin:$PATH"
here="$(cd "$(dirname "$0")" && pwd)"
exec "$here/../../../llama/bin/llama-server.exe" \
  -m "$here/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf" \
  --host 127.0.0.1 --port 9931 \
  -c 65536 -np 1 \
  --load-mode mmap --lazy-mode on \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0
```

| Option | Meaning |
|---|---|
| `-m` | The model file. For a model in several parts, the first one. Write its name in full, without variables or spaces |
| `--port 9931` | Where Rienda looks for the model |
| `-c 65536` | Context: how much text the model can hold at once, in tokens. Lower it to 32768 if memory runs out |
| `-np 1` | One request at a time, so the whole context goes to your chat |
| `--load-mode`, `--lazy-mode` | Qwen4 only: read its lookup table from disk instead of memory |
| `--temp`, `--top-p`, `--top-k`, `--min-p` | How varied the answers are: Qwen4's recommended values. For another model, use the ones on its page |

llama.cpp decides by itself how much of the model goes to the GPU; do not set `-ngl` or `-ot` unless you need to. Then start the model from **Settings → Model**.

See [Model launchers](#model-launchers) for what any launcher must do.

### LAN

Enter the server URL in **Settings → Providers**, in the form `http://192.168.1.20:8080/v1`. llama-server, Ollama, vLLM and LM Studio all work. Add a key only if the server requires one. Then pick the model and set its context window in **Settings → Model**.

### Remote

For Gemini, create a key in [Google AI Studio](https://aistudio.google.com/) and paste it in **Settings → Providers**. OpenAI has its own key there, and **Add a provider** takes any OpenAI-compatible API: a name, its base URL and a key.

Then add the models you want in **Settings → Providers → Models**: choose the provider and pick from its list. Gemini reports its context window; for other providers, set it there. Select the model to run in **Settings → Model**.

> [!NOTE]
> On Gemini's free tier, Google may use prompts and responses to improve its products, and human reviewers may read them.

### Optional components

**Memory embedder (recommended).** Indexes past chats on the CPU. It starts on first use once the model file is present. It runs llama.cpp from `llama/`: install it as in step 1 of [llama.cpp](#llamacpp), then get the model:

```bash
curl -L --create-dirs -o llama/models/embeddinggemma-2-Q8_0.gguf \
  https://huggingface.co/ggml-org/embeddinggemma-2-GGUF/resolve/main/embeddinggemma-2-Q8_0.gguf
```

**Web search.** Install Docker Desktop, then select **Start** in **Settings → Search**. Rienda runs one container, `rienda-searxng`, and stops it on exit.

**Desktop shortcut.** Starts Rienda without a console window. Create it in PowerShell:

```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$env:USERPROFILE\Desktop\Rienda.lnk")
$s.TargetPath = "C:\Windows\System32\conhost.exe"
$s.Arguments = '--headless "C:\Program Files\Git\bin\bash.exe" /c/Projects/Rienda/run.sh'
$s.IconLocation = "C:\Projects\Rienda\icon.ico"
$s.Save()
```

## Usage

### Workspaces

Each chat works either in a project or with no project. Select the project from the folder button in the message box, or add a folder with **Add project** in the sidebar. Any folder can be a project.

| | Project | No project |
|---|---|---|
| Edits | In place, after approval | Without approval |
| Undo | Yes | No |
| Lifetime | Permanent | Deleted with the chat |

### Approvals

Rienda asks before it writes to a project, runs a command or reads a file that looks like a secret. **Allow once** is always available. For writes and commands, **Always allow** saves the choice for the project, and for commands also for every project. Saved choices can be reviewed and removed in **Settings → Permissions**.

![An approval request before editing a project file](assets/screenshots/approval.png)

A project trusted for all commands is paused automatically in any chat that has read web content.

### Review and undo

The right panel lists the files a run changed. Open one and enable **Diff** to see the changes since the chat started. To revert a run, select **Undo changes** below its answer, then confirm.

![The Files panel with a diff of the edited file](assets/screenshots/files.png)

### Commands and shortcuts

| Input | Action |
|---|---|
| `@` | Attach a project file to the message |
| `/compact` | Summarize older turns to free context |
| `/clear` | Delete the chat's turns; press Enter twice within 3 seconds. Works without a model, and waits for a running task to finish |
| Typing during a run | Send a new instruction to steer the run |
| `Ctrl+K` | Command palette |
| `Ctrl+L` | Focus the message box |
| `/` | Search chats |
| `Esc` | Stop the run from the message box; with no run, open a new chat |

## Scripts

### `run.sh`

```mermaid
flowchart LR
    A["./run.sh"] --> B["Python venv<br>and packages"]
    B --> C["npm ci<br>and UI build"]
    C --> D["Backend<br>:8000"]
    D --> E["Edge app window"]
    E -- closed --> F["All processes stop"]
```

- Each step runs only when its inputs changed, so later starts take seconds.
- If the backend is already running, `run.sh` opens another window instead of a second backend.
- Closing the window stops the backend, the model server, the embedder, any dev servers and the SearXNG container.

### Model launchers

Every `strata/modelos/<model>/start.sh` appears in **Settings → Model** under its folder's name, as a model you can start. Only one runs at a time. A launcher must:

- serve on port 9931 (`--port 9931`);
- stay in the foreground until the model stops, so Rienda can stop it;
- set a context well above 6144 tokens, the room Rienda keeps for each answer;
- for llama.cpp, contain `-m <model>.gguf` with the name in full: Rienda matches it against the loaded model to tell which one is running. A launcher without `-m`, like the Strata one, counts as running once Rienda has started it.

## Troubleshooting

| Problem | Solution |
|---|---|
| `agent didn't start` | Check `etc/agent.log`; `PowerShell 7 missing` means its MSI version is not installed ([Quick start](#quick-start)) |
| `python` opens the Microsoft Store, or is not found | Install Python, open a new terminal, and turn off the `python.exe` alias in Windows **App execution aliases** |
| A model is not listed | It needs `strata/modelos/<model>/start.sh` |
| The model starts, then stops | Check `etc/llama.log`; usually a wrong model path or a port in use |
| `profile 'launch-rienda' is not saved` | Run step 2 of [Strata](#strata) in your own PowerShell window |
| Generation under 10 tokens/s | Close other programs that use the GPU or RAM, then try a smaller size or a lower context. With llama.cpp, switch to Strata |
| `CUDA error: misaligned address` | Run the GPU at stock clocks |
| The embedder does not start | `llama/bin/llama-server.exe` and `llama/models/embeddinggemma-2-Q8_0.gguf` must exist |

## Updating

```bash
cd /c/Projects/Rienda
git pull
./run.sh
```

## Documentation

- [`DESIGN.md`](DESIGN.md): the UI design system.
- [`web/README.md`](web/README.md): frontend development.

## License

MIT, see [`LICENSE`](LICENSE). The bundled IBM Plex fonts are licensed under the [SIL Open Font License](web/public/fonts/OFL.txt).
