# Rienda

A single-user coding and research agent for your own Windows PC, built for small models. It reads, edits and runs
code in your projects, searches the web through a local SearXNG and drives a headless browser, while you approve what
it does and can undo any change.

## Model modes

One at a time, with no fallback between them:

- **Local:** a `llama-server` (llama.cpp) on your PC. Nothing leaves the machine.
- **LAN:** any OpenAI-format server on your network (llama-server, Ollama, vLLM, LM Studio).
- **Remote:** a cloud provider called directly (just Gemini now).

Search, the browser and memory stay on your PC in every mode. API keys live separately, outside every
workspace, and never reach the shell, logs or UI.

## Requirements

Windows with Git Bash, Python 3, Node.js and Microsoft Edge. Docker Desktop if you want custom web search. For Local mode, your own
llama.cpp build and GGUF model inside `llama/` (not included: see `PRODUCT.md`, "Model servers").

## How to Run

```bash
./run.sh
```

It installs the Python and UI dependencies, builds the UI, starts the backend on `http://127.0.0.1:8000` and opens it
in an Edge app window (you can use it in any web browser). The model and the search engine are started from the UI. Closing the window stops everything
Rienda started ensuring no extra resources are used or lost when closing.

## Docs

- `PRODUCT.md`: what it does, how a run works, tools and permissions, API, data, and how to work on it.
- `DESIGN.md`: the UI's design system.
- `web/README.md`: the frontend dev loop.

## License

MIT (`LICENSE`). The bundled IBM Plex fonts are under the SIL Open Font License (`web/public/fonts/OFL.txt`).
