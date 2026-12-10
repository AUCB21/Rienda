<div align="center">

<img src="web/public/icon.png" width="88" alt="Rienda">

# Rienda

**A private coding and research agent for Windows, built for small local models.**

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white)
![GPU](https://img.shields.io/badge/GPU-6%20GB%20VRAM-76B900?logo=nvidia&logoColor=white)
![Model](https://img.shields.io/badge/model-Qwen3.5--4B-6E56CF)
![Modes](https://img.shields.io/badge/modes-Local%20%7C%20LAN%20%7C%20Remote-2F6FEB)
![License](https://img.shields.io/badge/license-MIT-3FB950)

[Quick start](#quick-start) · [Model setup](#model-setup) · [Usage](#usage) · [Scripts](#scripts) · [Troubleshooting](#troubleshooting)

</div>

![Rienda after a run: the steps it took, the diff it made, and the context it used](assets/screenshots/chat.png)

Rienda reads, edits and runs code in your projects, searches the web and drives a browser. Changes to a project need your approval, and any run can be undone. It is designed around a 4B model on a 6 GB GPU, and also works with a model on your network or a cloud API.

## Features

- **Three model modes.** Local runs a model server on your PC (`llama-server`, or Strata). LAN uses any OpenAI-compatible server on your network. Remote calls Gemini.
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
| Model | Qwen3.5-4B: Q6_K at 64K context, or Q8_0 at 24K. Qwen4-35B-A3B on [Strata](https://github.com/Niko1221/Strata) |
| Speed | About 50 tokens/s (Q6_K), 38 tokens/s (Q8_0). Qwen4-35B-A3B on Strata: about 35 tokens/s decoding |

Any NVIDIA GPU with 6 GB of VRAM or more should work. Without a GPU, use LAN or Remote mode.

## Quick start

**1. Install the prerequisites.**

```powershell
winget install Git.Git Python.Python.3.14 OpenJS.NodeJS
```

| Requirement | Purpose |
|---|---|
| Git for Windows | Git Bash runs `run.sh` and the model scripts |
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
    BE -- Local --> LS["llama-server<br>GPU, :9931"]
    BE -- LAN --> LAN["OpenAI-compatible<br>server"]
    BE -- Remote --> G["Gemini API"]
```

Search, the browser and memory run on your PC in every mode. In Local mode, prompts and code stay on your PC; web searches and browsed pages still use the internet. API keys are stored in `%APPDATA%\Rienda\.env`, outside every project, and are never passed to commands, logs or the UI.

## Model setup

Only one mode is active at a time. Select it in **Settings → Model**.

![Settings, Model page](assets/screenshots/settings-model.png)

### Local

Local mode runs llama.cpp from the `llama/` folder, which git ignores.

```text
llama/
├── llama-server.exe, *.dll     llama.cpp release files
├── run_qwen4b.sh               a launcher script
├── models/                     GGUF model files
└── slots/                      saved prompt caches (created automatically)
```

1. Download the Windows **CUDA 12** build from the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases) (`llama-<build>-bin-win-cuda-12.x-x64.zip`) and the matching `cudart-llama-bin-win-cuda-12.x-x64.zip`. Extract both directly into `llama/`. For AMD or Intel GPUs, use the Vulkan build instead.
2. Save this launcher as `llama/run_qwen4b.sh`. It downloads the model (about 4 GB) on first start:

   ```bash
   #!/usr/bin/env bash
   set -euo pipefail
   cd "$(dirname "$0")"
   exec ./llama-server.exe -hf unsloth/Qwen3.5-4B-GGUF:Q8_0 \
     --fit off -ngl 99 -c 24576 -np 1 --port 9931 -fa on --cache-type-k q8_0 --cache-type-v q8_0 --jinja \
     --spec-type ngram-simple --slot-save-path "$(cygpath -m "$PWD/slots")" "$@"
   ```

3. Start it from **Settings → Model**, or from the model picker in the message box.

See [Model launchers](#model-launchers) to use another model or tune the context size.

A launcher may also start [Strata](https://github.com/Niko1221/Strata) instead of `llama-server`, listening on port 9931. Rienda counts its tokens exactly; Strata keeps no saved prompt cache.

### LAN

Enter the server URL in **Settings → Providers**, in the form `http://192.168.1.20:8080/v1`. llama-server, Ollama, vLLM and LM Studio all work. Add a key only if the server requires one. Then pick the model and set its context window in **Settings → Model**.

### Remote

Create a key in [Google AI Studio](https://aistudio.google.com/) and paste it in **Settings → Providers**. Only Gemini is implemented; Anthropic and OpenAI models fail with an error.

> [!NOTE]
> On Gemini's free tier, Google may use prompts and responses to improve its products, and human reviewers may read them.

### Optional components

**Memory embedder (recommended).** Indexes past chats on the CPU. It starts on first use once the model file is present, and reuses `llama/llama-server.exe` from the Local setup:

```bash
curl -L -o llama/models/embeddinggemma-2-Q8_0.gguf \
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

Every `llama/*.sh` file appears in **Settings → Model** as a model you can start. A launcher runs `llama-server.exe` on port 9931, and only one runs at a time. Point it at a model with `-m models/<file>.gguf` or download one with `-hf <repo>:<quant>`.

| Flag | Purpose |
|---|---|
| `--port 9931` | Sets the port Rienda expects. Required |
| `-np 1` | Serves one request at a time. Required |
| `--jinja` | Applies the model's chat template, needed for tool calls. Required |
| `-ngl 99` | Keeps every layer on the GPU |
| `-c` | Sets the context size in tokens. Rienda adapts to it |
| `-fa on --cache-type-k q8_0 --cache-type-v q8_0` | Halves the KV cache memory |
| `--spec-type ngram-simple` | Speeds up file edits by 55 to 60 percent with identical output; new code is 3 to 5 percent slower |
| `--slot-save-path` | Saves each chat's prompt cache, so long chats resume in about a second |

**Sizing the context.** If the context does not fit in VRAM, Windows moves part of it to system RAM and generation slows sharply. To check the fit, start the launcher once by hand and read the projection:

```bash
cd /c/Projects/Rienda/llama
./run_qwen4b.sh --fit on -lv 4 2>&1 | grep projected
```

Stop it with Ctrl+C once the line appears. Leave a few hundred MiB free. On a 6 GB card, Qwen3.5-4B Q6_K fits at 64K and Q8_0 at 24K. The **Machine** tab in the right panel warns when the model spills into system RAM.

## Configuration and data

| Path | Contents |
|---|---|
| `etc/agent.db` | Chats, runs and the memory index |
| `etc/settings.json` | Settings changed in the UI |
| `etc/permissions.json` | Saved approvals |
| `etc/memory.md` | Facts remembered across chats, editable |
| `etc/*.log` | Logs for the backend, model server and embedder |
| `%APPDATA%\Rienda\.env` | API keys and the LAN URL |

`etc/` is not tracked by git. Back it up to keep your chats and memory.

| Port | Service |
|---|---|
| 8000 | Backend and UI |
| 9931 | Local model server |
| 9932 | Memory embedder |
| 8888 | SearXNG |

## Troubleshooting

| Problem | Solution |
|---|---|
| `agent didn't start` | Check `etc/agent.log` |
| A launcher is not listed | It must be a `.sh` file directly inside `llama/` |
| The model starts, then stops | Check `etc/llama.log`; usually a wrong model path or a port in use |
| Generation under 10 tokens/s | The context does not fit in VRAM; lower `-c` |
| `CUDA error: misaligned address` | Run the GPU at stock clocks |
| `./llama-server.exe: No such file` | Extract the llama.cpp zip directly into `llama/`, not a subfolder |

## Updating

```bash
cd /c/Projects/Rienda
git pull
./run.sh
```

## Documentation

- [`PRODUCT.md`](PRODUCT.md): architecture, tools, API and benchmarks.
- [`DESIGN.md`](DESIGN.md): the UI design system.
- [`web/README.md`](web/README.md): frontend development.

## License

MIT, see [`LICENSE`](LICENSE). The bundled IBM Plex fonts are licensed under the [SIL Open Font License](web/public/fonts/OFL.txt).
