# Product improvement ideas — Rienda

Ideas to evaluate. None of this is a commitment or a spec; nothing here is built. What Rienda does today is in `PRODUCT.md`.

## Context

Rienda's users are developers who run small open-source models locally. Those models do poorly on open-ended agentic tasks. Rienda should offer bounded tasks where a small model does well, useful when you run out of tokens on a large hosted provider.

## Design principle

Each feature is a fixed flow that Rienda orchestrates. The small model does one step at a time and does not decide on its own what to do next.

## Ideas

1. **Diffs and commits.** Rienda collects the `git diff`; the model summarizes it and proposes a commit message.
2. **Questions about your repo or docs.** Uses the per-project index of the planned RAG and answers by citing files (e.g. "where is login validated?").
3. **Keep going without tokens.** Rienda reads the plan or handoff the large agent left behind and moves small tasks forward: tests, docstrings, renames.
4. **Rienda Study** (already listed under Planned in `PRODUCT.md`):
   - Flashcards and multiple choice that cite the source page.
   - Spaced repetition on what you got wrong.
   - Open questions with grading.
   - An "explain it simply" mode.
   - Concept maps and timelines generated as Mermaid and rendered by Rienda.

## Rienda Study: possible additions

Ideas to evaluate, not specs.

1. **Spaced repetition.** Rienda asks again about missed items on the right days.
2. **Open questions with correction.** The user answers in their own words and the local model corrects the answer.
3. **"Explain it simply" mode.** The model restates a passage in plain terms.
4. **Concept maps and timelines.** The small model writes them as Mermaid and Rienda renders them. No free-form drawings: small models can't do them.
