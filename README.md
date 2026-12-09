<div align="center">

<img src="web/public/icon.png" width="96" alt="Rienda icon">

# Rienda

**A private coding and research agent for your own Windows PC, built for small models.**
It reads, edits and runs code in your projects, searches the web and drives a browser, while you approve what it does and can undo any change.

![OS](https://img.shields.io/badge/OS-Windows_10%20%7C%2011-0078D4?logo=windows)
![GPU](https://img.shields.io/badge/GPU-6_GB_is_enough-76B900?logo=nvidia)
![model](https://img.shields.io/badge/model-Qwen3.5--4B-8A2BE2)
![modes](https://img.shields.io/badge/modes-Local%20%7C%20LAN%20%7C%20Remote-blue)
![license](https://img.shields.io/badge/license-MIT-green)

[Quick start](#quick-start) · [How it works](#how-it-works) · [Setup guide](guides/setup.md) · [The .sh scripts](guides/scripts.md) · [Using Rienda](guides/using.md)

</div>

---

A 4-billion-parameter model on a 6 GB graphics card can do real agent work if everything around it is built for it. Rienda is that harness: short prompts, a context that adapts to the server's size, approvals for anything risky, and a checkpoint before every edit. Run it fully offline, against a model on your network, or with a cloud key.

## Highlights

- **Three model modes, one at a time:** Local (`llama-server` on this PC, nothing leaves it), LAN (any OpenAI-format server: llama-server, Ollama, vLLM, LM Studio) or Remote (Gemini).
- **Edits you can undo:** every project change is checkpointed first; undo any run from the UI.
- **You approve what matters:** writes outside the chat's folder, shell commands and secret-looking files ask first, with *once*, *always* or *deny*.
- **Web search without a key:** a local SearXNG in Docker, plus a headless browser (Playwright) for pages that need one.
- **Memory across chats:** a CPU-only embedding model indexes past chats, so nothing extra lands on the GPU.
- **Nothing left running:** closing the window stops every process Rienda started (model, search engine, dev servers).

## Tested on

| | |
|---|---|
| GPU | NVIDIA GeForce GTX 1660 Super, 6 GB VRAM |
| CPU | AMD Ryzen 5 5600, 6 cores |
| RAM | 32 GB |
| OS | Windows 10 Pro 22H2 |
| Model | Qwen3.5-4B Q6_K, 64K context, about 50 tok/s |
| Tools | Python 3.14, Node 26, Git for Windows 2.56, llama.cpp b12318 |

Any NVIDIA GPU with 6 GB or more should work. With no GPU, use LAN or Remote mode.

## Quick start

You need [Git for Windows](https://git-scm.com/download/win) (for Git Bash), [Python 3.12+](https://www.python.org/downloads/), [Node.js 22+](https://nodejs.org/) and Microsoft Edge (already on Windows). [Docker Desktop](https://www.docker.com/products/docker-desktop/) is only needed for web search.

```powershell
winget install Git.Git Python.Python.3.14 OpenJS.NodeJS
```

Then, in **Git Bash**:

```bash
mkdir -p /c/Projects && cd /c/Projects
git clone https://github.com/AUCB21/Rienda.git
cd Rienda
./run.sh
```

The first run installs everything and builds the UI (a few minutes). Rienda then opens in its own window at `http://127.0.0.1:8000`.

```mermaid
flowchart LR
    A["./run.sh"] --> B["Python venv +<br>requirements.txt"]
    B --> C["npm ci +<br>UI build"]
    C --> D["backend on<br>127.0.0.1:8000"]
    D --> E["Edge app window"]
    E -- "you close it" --> F["everything Rienda<br>started stops"]
```

Steps 2 and 3 only run again when `requirements.txt` or the UI source changes, so later starts take seconds.

**Next:** pick where the model comes from. Local mode needs llama.cpp and a model file in `llama/`; the [setup guide](guides/setup.md) walks through it in about 10 minutes. LAN and Remote need only a URL or a key, entered in **Settings → Providers**.

> [!IMPORTANT]
> Rienda works on projects in **`C:\Projects\<name>`**. It can read and write only there, so keep your code (and Rienda itself) under `C:\Projects`.

## How it works

```mermaid
flowchart TB
    subgraph PC["Your PC"]
        UI["Rienda window<br>(React UI)"] <--> BE["Backend<br>FastAPI · 127.0.0.1:8000"]
        BE --> TOOLS["Tools<br>files · shell · undo"]
        BE --> SX["SearXNG<br>Docker · :8888"]
        BE --> PW["Headless browser<br>Playwright"]
        BE --> EMB["Memory embedder<br>CPU · :9932"]
        TOOLS --> PROJ[("C:\Projects\&lt;name&gt;")]
    end
    BE -- "Local" --> LS["llama-server<br>GPU · :9931"]
    BE -- "LAN" --> LAN["OpenAI-format server<br>on your network"]
    BE -- "Remote" --> CLOUD["Gemini API"]
```

Search, the browser and memory stay on your PC in every mode. API keys are stored in `%APPDATA%\Rienda\.env`, outside every project, and never reach the shell, the logs or the UI.

A run, step by step:

```mermaid
sequenceDiagram
    actor You
    participant R as Rienda
    participant M as Model
    You->>R: ask
    loop until the answer is ready
        R->>M: prompt (sized to the model's context)
        M-->>R: a tool call
        alt risky (write to a project, command, secret file)
            R->>You: Allow once · Always · Deny?
            You-->>R: choice
        end
        R->>R: checkpoint the project, then run the tool
    end
    R-->>You: answer + the files it changed (undo any time)
```

## Guides

| Guide | What's in it |
|---|---|
| [Setup](guides/setup.md) | Install, download llama.cpp and a model, LAN and Remote keys, web search, a desktop shortcut |
| [The .sh scripts](guides/scripts.md) | `run.sh` line by line, model launchers in `llama/`, writing your own for another model or GPU |
| [Using Rienda](guides/using.md) | Projects, approvals, undo, slash commands, the file pane, where files and logs live |
| [`PRODUCT.md`](PRODUCT.md) | The full reference: how a run works, tools, API, data, benchmarks |
| [`DESIGN.md`](DESIGN.md) | The UI's design system |
| [`web/README.md`](web/README.md) | The frontend dev loop |

## License

MIT ([`LICENSE`](LICENSE)). The bundled IBM Plex fonts are under the SIL Open Font License ([`web/public/fonts/OFL.txt`](web/public/fonts/OFL.txt)).
