# Setup

From a fresh Windows PC to a first answer. Each part after **1** is optional; pick the model source that fits your machine.

```mermaid
flowchart TD
    A["1 · Install the tools<br>and clone Rienda"] --> B{"Where does the<br>model run?"}
    B -- "this PC, NVIDIA GPU" --> L["2a · Local<br>llama.cpp + a GGUF model"]
    B -- "another machine" --> N["2b · LAN<br>paste the server URL"]
    B -- "the cloud" --> R["2c · Remote<br>paste a Gemini key"]
    L --> M["3 · Memory embedder<br>(recommended)"]
    N --> M
    R --> M
    M --> S["4 · Web search<br>(Docker, optional)"]
    S --> D["5 · Desktop shortcut<br>(optional)"]
```

## 1. Install the tools and clone

| Tool | Why | Install |
|---|---|---|
| Git for Windows | Git Bash runs `run.sh` and the model scripts | `winget install Git.Git` |
| Python 3.12+ | the backend | `winget install Python.Python.3.14` |
| Node.js 22+ | builds the UI; runs the headless browser | `winget install OpenJS.NodeJS` |
| Microsoft Edge | the app window | already on Windows |
| Docker Desktop | web search only | [docker.com](https://www.docker.com/products/docker-desktop/) |

Open **Git Bash** (Start menu) and clone into `C:\Projects`:

```bash
mkdir -p /c/Projects && cd /c/Projects
git clone https://github.com/AUCB21/Rienda.git
cd Rienda
./run.sh
```

> [!IMPORTANT]
> Rienda reads and writes only under `C:\Projects`. Your projects go in `C:\Projects\<name>`; the sidebar's **New project** creates one there.

When the window opens, open **Settings → Model** and pick a mode: **Local**, **LAN** or **Remote**. Only one is active at a time, and there is no fallback between them.

## 2a. Local: a model on this PC

Everything for Local mode lives in `llama/`, which git ignores: binaries and models are never committed.

```text
Rienda/
└── llama/
    ├── llama-server.exe        ← from the llama.cpp release zip
    ├── ggml-*.dll, cu*.dll     ← same zip + the cudart zip
    ├── run_qwen4b.sh           ← a launcher: the UI lists every llama/*.sh
    ├── models/
    │   ├── <your model>.gguf
    │   └── embeddinggemma-2-Q8_0.gguf   ← memory embedder (step 3)
    └── slots/                  ← prompt caches, created by itself
```

**1. Download llama.cpp.** From the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases), take the Windows **CUDA 12** zip (`llama-<build>-bin-win-cuda-12.x-x64.zip`) and the matching **cudart** zip (`cudart-llama-bin-win-cuda-12.x-x64.zip`). Extract both straight into `llama/`, so `llama/llama-server.exe` exists. For an AMD or Intel GPU take the **Vulkan** zip instead (no cudart needed).

**2. Add a launcher.** The easiest one downloads the model by itself on first start. Save it as `llama/run_qwen4b.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec ./llama-server.exe -hf unsloth/Qwen3.5-4B-GGUF:Q8_0 \
  -ngl 99 -c 24576 -np 1 --port 9931 -fa on --cache-type-k q8_0 --cache-type-v q8_0 --jinja \
  --slot-save-path "$(cygpath -m "$PWD/slots")" "$@"
```

The flags, and how to size the context for your GPU, are explained in [The .sh scripts](scripts.md#model-launchers-llamash).

**3. Start it.** In **Settings → Model**, press **Start run_qwen4b.sh** (or pick it in the model picker under the message box). The first start downloads about 4 GB; after that it starts in seconds. The model server always listens on `127.0.0.1:9931`.

> [!TIP]
> Watch `etc/llama.log` (or the right panel's **Machine** tab) during the first start. "CUDA error" or a crash usually means the context (`-c`) is too large for your VRAM: halve it and start again.

## 2b. LAN: a model on another machine

Any OpenAI-format server works: llama-server, Ollama, vLLM or LM Studio. In **Settings → Providers**, paste its URL, ending in `/v1`:

```text
http://192.168.1.20:8080/v1
```

Add an API key only if that server asks for one. Then add the model's id and its context size in **Settings → Model**. Your prompts and files go to that server and nowhere else.

## 2c. Remote: Gemini

Get a key at [Google AI Studio](https://aistudio.google.com/), then paste it in **Settings → Providers**. Keys are saved in `%APPDATA%\Rienda\.env`, outside every project, and are never shown again, logged or passed to commands.

> [!NOTE]
> On Gemini's free tier, Google may use what you send to improve its products, and human reviewers may read it.

## 3. Memory embedder (recommended)

Rienda indexes past chats with a small embedding model that runs on the CPU (0 MB of VRAM). It starts by itself when needed; it only has to be in place:

```bash
cd /c/Projects/Rienda
curl -L -o llama/models/embeddinggemma-2-Q8_0.gguf \
  https://huggingface.co/ggml-org/embeddinggemma-2-GGUF/resolve/main/embeddinggemma-2-Q8_0.gguf
```

It uses `llama/llama-server.exe`, so step 2a's download is needed for this even in LAN or Remote mode.

## 4. Web search (optional)

Web search uses [SearXNG](https://github.com/searxng/searxng), a keyless metasearch engine, in Docker. Install Docker Desktop, then press **Start** in **Settings → Search**. Rienda starts Docker Desktop if needed and runs one container, `rienda-searxng` on `localhost:8888`. It stops the container when you close Rienda.

## 5. Desktop shortcut (optional)

A shortcut that starts Rienda with no console window. Run in PowerShell:

```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$env:USERPROFILE\Desktop\Rienda.lnk")
$s.TargetPath = "C:\Windows\System32\conhost.exe"
$s.Arguments = '--headless "C:\Program Files\Git\bin\bash.exe" /c/Projects/Rienda/run.sh'
$s.IconLocation = "C:\Projects\Rienda\icon.ico"
$s.Save()
```

## Check it works

| Check | Where |
|---|---|
| The app answers | `http://127.0.0.1:8000` opens the UI |
| The model is ready | an empty chat says "… is ready." |
| Search is up | **Settings → Search** says SearXNG is running |
| Something failed | `etc/agent.log` (backend), `etc/llama.log` (model), `etc/embed.log` (embedder) |

## Ports

| Port | What |
|---|---|
| 8000 | Rienda's backend and UI |
| 9931 | the Local model server |
| 9932 | the memory embedder (CPU) |
| 8888 | SearXNG |

All of them listen on this PC only.
