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

Any NVIDIA GPU with 6 GB of VRAM or more should work. Without a GPU, use LAN or Remote mode.

## Quick start

**1. Install the prerequisites.**

```powershell
winget install Git.Git Microsoft.PowerShell Python.Python.3.14 OpenJS.NodeJS
```

Then open a new terminal, so it finds the new programs.

| Requirement | Purpose |
|---|---|
| Git for Windows | Git Bash runs `run.sh` and the model scripts |
| PowerShell 7 | Runs the agent's commands; Rienda does not start without it |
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
   nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv   # NVIDIA only
   [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)   # RAM, GB
   Get-PSDrive -PSProvider FileSystem | Select-Object Name, @{n="FreeGB";e={[math]::Round($_.Free/1GB)}}
   ```

2. **Recommend a mode** with [Which option to choose](#which-option-to-choose). Give one recommendation, the reason, the download size and what leaves the PC. Wait for the user's choice.
3. **Install** the prerequisites and Rienda with [Quick start](#quick-start). `run.sh` stays in the foreground until the app window closes, so run it in the background or let the user start it.
4. **Set up the model.** Remote: the user creates the key and pastes it in **Settings → Providers**; never ask for it in the chat. Local: follow [Local](#local) to install llama.cpp, download the model and write `start.sh`.
5. **Verify.** The user starts the model in **Settings → Model** and sends a message. In Local mode, `curl http://127.0.0.1:9931/health` answers `{"status":"ok"}` once the model has loaded. If something fails, read `etc/agent.log` and `etc/llama.log`, then [Troubleshooting](#troubleshooting).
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
| No dedicated GPU, or less than 24 GB of RAM and VRAM combined | **Remote** with Gemini | Nothing to download, and larger models than a PC can run. Prompts and code go to the provider |
| GPU with 6 GB of VRAM or more, and 24 GB or more combined | **Local** with Qwen4-35B-A3B | Private, no usage cost, works on projects offline. Needs a large download and is slower than a cloud model |
| Another computer already serves a model | **LAN** | Uses that computer's GPU |

If in doubt, start with Remote: it takes minutes, and you can switch to Local later without losing chats.

**Why Qwen4-35B-A3B.** It is a mixture-of-experts model: it has 35 billion parameters but uses about 3 billion for each token. The parts that do not fit in the GPU can stay in RAM and it still runs at a usable speed, so a 6 GB card can run a model far larger than its memory. It was also trained for coding and tool use, which is what Rienda asks of it.

**Which file.** The same model comes in several compressed sizes (quantizations). A larger file is more accurate and needs more memory. Add your RAM and VRAM, then pick from [unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF):

| RAM + VRAM | Quantization | Download | Notes |
|---|---|---|---|
| 24 to 27 GB | `UD-IQ2_M` | 27 GB | Noticeably less accurate; compare it with Remote |
| 28 to 35 GB | `UD-IQ3_S` | 30 GB | |
| 36 to 47 GB | `UD-IQ4_XS` | 32 GB | Recommended |
| 48 GB or more | `UD-Q4_K_XL` | 37 GB | Most accurate of the four |

The ranges leave about 8 GB for Windows and the conversation. Each download includes an 11.5 GB lookup table that is read from disk, so keep the model on an SSD.

### Local

Rienda starts and stops a model through its launcher, a `start.sh` script in the model's own folder. Two engines can run the model:

| Engine | Use it for |
|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) (`llama-server`) | The simplest setup, and any GGUF model. Start here |
| [Strata](https://github.com/Niko1221/Strata) | More speed with mixture-of-experts models larger than your VRAM |

```text
llama/
└── bin/                        llama.cpp: llama-server.exe and its DLLs
strata/
└── modelos/
    └── <model>/                one folder per model, whichever engine it uses
        ├── start.sh            the launcher Rienda lists and runs
        └── <model>.gguf        the weights
```

Git ignores `llama/` and `strata/`. Run the commands below in Git Bash, from the Rienda folder.

**1. Install llama.cpp.** From its [releases](https://github.com/ggml-org/llama.cpp/releases), open a recent build (`b` and a number) that lists Windows files, and extract into `llama/bin/`:

| GPU | Files |
|---|---|
| NVIDIA RTX or GTX 16, driver 580 or later | `llama-<build>-bin-win-cuda-13.x-x64.zip` and `cudart-llama-bin-win-cuda-13.x-x64.zip` |
| NVIDIA GTX 10, or an older driver | The same two files with `cuda-12.4` |
| AMD or Intel | `llama-<build>-bin-win-vulkan-x64.zip` |

`llama/bin/llama-server.exe --list-devices` must list your GPU.

**2. Download the model.** For `UD-IQ4_XS`; for another size, change `Q`. Run it again to resume an interrupted download.

```bash
Q=UD-IQ4_XS
for n in 1 2; do
  f=Qwen4-35B-A3B-$Q-0000$n-of-00002.gguf
  curl -L -C - --create-dirs -o strata/modelos/qwen4-35b-a3b/$f \
    https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/$Q/$f
done
```

**3. Create `strata/modelos/qwen4-35b-a3b/start.sh`:**

```bash
#!/usr/bin/env bash
set -euo pipefail
export PATH="/usr/bin:/bin:$PATH"
here="$(cd "$(dirname "$0")" && pwd)"
exec "$here/../../../llama/bin/llama-server.exe" \
  -m "$here/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf" \
  --host 127.0.0.1 --port 9931 \
  -c 65536 -np 1 \
  --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0
```

| Option | Meaning |
|---|---|
| `-m` | The model file. For a model in several parts, the first one. Write its name in full, without variables or spaces |
| `--port 9931` | Where Rienda looks for the model |
| `-c 65536` | Context: how much text the model can hold at once, in tokens. Use 131072 if memory allows, or 32768 if it runs out |
| `-np 1` | One request at a time, so the whole context goes to your chat |
| `--load-mode`, `--lazy-mode`, `-ot` | Qwen4 only: read its lookup table from disk instead of memory |
| `--temp`, `--top-p`, `--top-k`, `--min-p` | How varied the answers are: Qwen4's recommended values. For another model, use the ones on its page |

llama.cpp decides by itself how much of the model goes to the GPU; do not set `-ngl` unless you need to. Save the file with LF line endings.

**4. Start it** from **Settings → Model**, or from the model picker in the message box.

**Strata.** Install it and choose a model with its [setup guide for agents](https://github.com/Niko1221/Strata/blob/main/docs/AI_SETUP.md). Run its installer in your own terminal, not from an agent inside a desktop app, which may install it where Rienda cannot see it. Two rules for its `start.sh`:

- `strata launch` leaves the server in the background, where Rienda cannot stop it. Save a preset with `strata launch --save-preset rienda`, stop it with `strata launch --stop`, and have the launcher run `strata serve --profile launch-rienda --host 127.0.0.1 --port 9931`, which stays in the foreground.
- Add the comment line `# -m <file>.gguf` with the file name that `http://127.0.0.1:9931/props` reports in `model_path`.

See [Model launchers](#model-launchers) for the full contract.

### LAN

Enter the server URL in **Settings → Providers**, in the form `http://192.168.1.20:8080/v1`. llama-server, Ollama, vLLM and LM Studio all work. Add a key only if the server requires one. Then pick the model and set its context window in **Settings → Model**.

### Remote

For Gemini, create a key in [Google AI Studio](https://aistudio.google.com/) and paste it in **Settings → Providers**. OpenAI has its own key there, and **Add a provider** takes any OpenAI-compatible API: a name, its base URL and a key.

Then add the models you want in **Settings → Providers → Models**: choose the provider and pick from its list. Gemini reports its context window; for other providers, set it there. Select the model to run in **Settings → Model**.

> [!NOTE]
> On Gemini's free tier, Google may use prompts and responses to improve its products, and human reviewers may read them.

### Optional components

**Memory embedder (recommended).** Indexes past chats on the CPU. It starts on first use once the model file is present. It runs llama.cpp from `llama/`: extract the Windows llama.cpp release into `llama/bin/` (`llama-server.exe` and its DLLs), then get the model:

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
- keep a line with `-m <model>.gguf` (a comment is enough): Rienda matches it against the loaded model to tell which one is running.

## Troubleshooting

| Problem | Solution |
|---|---|
| `agent didn't start` | Check `etc/agent.log`; `PowerShell 7 missing` means it is not installed |
| `python` opens the Microsoft Store, or is not found | Install Python, open a new terminal, and turn off the `python.exe` alias in Windows **App execution aliases** |
| A model is not listed | It needs `strata/modelos/<model>/start.sh` |
| The model starts, then stops | Check `etc/llama.log`; usually a wrong model path or a port in use |
| Generation under 10 tokens/s | The model does not fit in VRAM; lower the context (`-c` in llama.cpp, `--max-context` in Strata) |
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
