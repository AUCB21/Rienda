# The .sh scripts

Rienda has two kinds of shell script, both run by Git Bash:

| Script | Runs | Started by |
|---|---|---|
| `run.sh` | the whole app | you (or the desktop shortcut) |
| `llama/run_*.sh` | one model server | the UI, one at a time |

## `run.sh`: start the app

```mermaid
flowchart TD
    S(["./run.sh"]) --> V{".venv exists?"}
    V -- no --> V1["python -m venv .venv"] --> P
    V -- yes --> P{"requirements.txt newer<br>than the last install?"}
    P -- yes --> P1["pip install -r requirements.txt"] --> N
    P -- no --> N{"package-lock.json newer<br>than node_modules?"}
    N -- yes --> N1["npm ci"] --> B
    N -- no --> B{"UI source newer<br>than web/dist?"}
    B -- yes --> B1["npm run build"] --> U
    B -- no --> U{"backend already<br>answering on :8000?"}
    U -- yes --> W["open another window"]
    U -- no --> R["start backend/main.py<br>(log: etc/agent.log)"] --> W2["open the Edge app window"]
    W2 -- "window closed" --> Q["POST /api/quit → everything stops"]
```

What that means in practice:

- **First run:** a few minutes (installs and builds). **Later runs:** seconds; each step is skipped unless its inputs changed.
- **Running it twice** opens a second window on the same backend; it never starts a second backend.
- **Closing the window** stops the backend and everything it started: the model server, the embedder, dev servers the agent ran, the browser, and the SearXNG container.
- **If it fails**, it prints `agent didn't start: see etc/agent.log`. That log has the reason.

Paths it assumes: Edge at `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`. The window uses its own Edge profile in `.edge-profile/`, so it gets its own taskbar icon and doesn't touch your browser.

To use another browser instead, open `http://127.0.0.1:8000` in it. Rienda keeps running until you close the app window.

## Model launchers: `llama/*.sh`

**Settings → Model** lists every `llama/*.sh` as a model you can start. A launcher is just a script that runs `llama-server.exe` on port **9931**. Only one runs at a time: stop it before starting another.

### Two ways to point at a model

**A file you downloaded** (`-m`):

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec ./llama-server.exe -m models/Qwen3.5-4B-Q6_K.gguf \
  -ngl 99 -c 65536 -np 1 --port 9931 -fa on --cache-type-k q8_0 --cache-type-v q8_0 --jinja \
  --spec-type ngram-simple --slot-save-path "$(cygpath -m "$PWD/slots")" "$@"
```

**A Hugging Face repo** (`-hf`): llama-server downloads the file on first start and caches it.

```bash
exec ./llama-server.exe -hf unsloth/Qwen3.5-4B-GGUF:Q8_0 \
  -ngl 99 -c 24576 -np 1 --port 9931 -fa on --cache-type-k q8_0 --cache-type-v q8_0 --jinja \
  --slot-save-path "$(cygpath -m "$PWD/slots")" "$@"
```

The UI shows each launcher by its file name, so name it after the model: `run_qwen4b_q8.sh`.

### Every flag, and why

| Flag | What it does | Keep it? |
|---|---|---|
| `--port 9931` | where Rienda looks for the Local model | **required** |
| `-np 1` | one request at a time; the agent never sends two | **required** |
| `--jinja` | uses the model's own chat template, needed for tool calls | **required** |
| `-ngl 99` | every layer on the GPU. One layer on the CPU costs 30-45% speed | yes |
| `-c 65536` | context size in tokens. Rienda adapts to whatever you set | tune it |
| `-fa on --cache-type-k q8_0 --cache-type-v q8_0` | flash attention and an 8-bit KV cache: half the memory of the default | yes |
| `--spec-type ngram-simple` | drafts tokens by copying text already in the context; editing a file runs 55-60% faster, same output | yes |
| `--slot-save-path …/slots` | saves each chat's prompt cache to disk: a 31K-token chat resumes in about 1 s instead of 3 min | yes |
| `"$@"` | passes along any extra flags | yes |

### Size the context for your GPU

Too large a context makes Windows quietly move VRAM into system RAM, and generation drops to single-digit tokens per second. To find the fit, start the server once by hand with `--fit on -lv 4` added, and read the line `projected to use N MiB of device memory vs. M MiB`:

```bash
cd /c/Projects/Rienda/llama
./run_qwen4b.sh --fit on -lv 4 2>&1 | grep projected
```

Keep a few hundred MiB spare. Reference points measured on a 6 GB GTX 1660 Super:

| Model | Context | VRAM used / free | Generation |
|---|---|---|---|
| Qwen3.5-4B Q6_K (3.3 GB) | 64K | 4813 / 5138 MiB | 57 tok/s empty, 29 tok/s at 64K |
| Qwen3.5-4B Q8_0 (4.2 GB) | 24K | 4904 / 5138 MiB | about 38 tok/s |

Once the model runs, the right panel's **Machine** tab warns if it spills into system RAM.

### Common problems

| Symptom | Fix |
|---|---|
| Not listed in Settings → Model | the file must be `llama/<name>.sh`, directly in `llama/` |
| Starts, then stops | read `etc/llama.log`; usually a wrong model path or the port is taken |
| `CUDA error: misaligned address` | run the GPU at stock clocks; if it persists, use `-fa on` → `-fa off`, drop the `--cache-type` flags and halve `-c` |
| Very slow (under 10 tok/s) | the context doesn't fit: lower `-c` |
| `bash: ./llama-server.exe: No such file` | extract the llama.cpp zip straight into `llama/`, not into a subfolder |
