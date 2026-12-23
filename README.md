<div align="center">

<img src="web/public/icon.png" width="88" alt="Rienda">

# Rienda

**A private coding and research agent for Windows, built for small local models.**

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white)
![GPU](https://img.shields.io/badge/GPU-6%20GB%20VRAM-76B900?logo=nvidia&logoColor=white)
![Model](https://img.shields.io/badge/model-Qwen4--35B--A3B-6E56CF)
![Modes](https://img.shields.io/badge/modes-Local%20%7C%20LAN%20%7C%20Remote-2F6FEB)
![License](https://img.shields.io/badge/license-MIT-3FB950)

[Quick start](#quick-start) · [Model setup](#model-setup) · [Usage](#usage) · [Scripts](#scripts) · [Troubleshooting](#troubleshooting)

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
    BE -- Local --> LS["Strata or llama.cpp<br>GPU, :9931"]
    BE -- LAN --> LAN["OpenAI-compatible<br>server"]
    BE -- Remote --> G["Gemini, OpenAI or<br>compatible API"]
```

Search, the browser and memory run on your PC in every mode. In Local mode, prompts and code stay on your PC; web searches and browsed pages still use the internet. API keys are stored in `%APPDATA%\Rienda\.env`, outside every project, and are never passed to commands, logs or the UI.

## Model setup

Only one mode is active at a time. Select it in **Settings → Model**.

![Settings, Model page](assets/screenshots/settings-model.png)

### Local

Rienda starts and stops a model through its launcher, a `start.sh` script. The engine behind it is your choice, depending on the model you want to run:

| Engine | Use it for |
|---|---|
| [Strata](https://github.com/Niko1221/Strata) | Mixture-of-experts models larger than your VRAM, such as Qwen4-35B-A3B |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) (`llama-server`) | Any GGUF that fits your GPU |

The recommended model is **Qwen4-35B-A3B**. There is also an optional fine-tune of it, distilled from larger models working in Rienda, that handles Rienda's tools better.

Each model has its own folder in `strata/modelos/`, whichever engine it uses. Git ignores `strata/` and `llama/`.

```text
strata/
├── control/                    the Strata engine
├── home/                       Strata's state and logs
└── modelos/
    ├── <model>/                one folder per model
    │   ├── start.sh            the launcher Rienda lists and runs
    │   ├── <model>.gguf        the weights
    │   ├── pack/               Strata only: precomputed from the GGUF
    │   └── config.json         Strata only: paths, context and GPU flags
    └── _compartido/            Strata only: files several models share
llama/
└── bin/                        llama.cpp: llama-server.exe and its DLLs
```

1. Install the engine: Strata into `strata/control/` and `strata/home/`, or the Windows llama.cpp release into `llama/bin/`.
2. Create `strata/modelos/<model>/` with the GGUF and a `start.sh`. Strata also needs `pack/` (made with `control/tools/iq_pack.py`) and `config.json`.
3. Start it from **Settings → Model**, or from the model picker in the message box.

See [Model launchers](#model-launchers) for what a `start.sh` must do.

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
- keep a line with `-m <model>.gguf` (a comment is enough): Rienda matches it against the loaded model to tell which one is running.

## Troubleshooting

| Problem | Solution |
|---|---|
| `agent didn't start` | Check `etc/agent.log` |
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
