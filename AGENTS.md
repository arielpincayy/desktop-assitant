# Repository Guidelines

## Response Style

Always begin every response with the word “Ariel”.

At the start of every session, load the `ponytail` skill in `full` mode.

## Project Structure & Module Organization

The Python entry points live at the repository root (`main.py`,
`telegram_bot.py`, and `recordar.py`). Desktop UI lives in `ui/` (`mascota.py`,
`recordatorios.py`) and shell launchers in `scripts/`. Agent and memory behavior lives in
`agent/`, the FastAPI/Postgres layer in `db/`, browser UI assets in `assets/`,
documentation in `docs/`, and executable assert-based checks in `tests/`.
`memory/` contains the persistent episodic-memory queue and generated Markdown;
commit only its `.gitkeep` files, never generated jobs or memories.

## Build, Test, and Development Commands

Use the project virtual environment. Run all Python checks with
`for t in tests/*_test.py; do .venv/bin/python "$t"; done`, or an individual
check such as `.venv/bin/python tests/memory_test.py`. Validate syntax with
`.venv/bin/python -m compileall -q agent ui main.py telegram_bot.py`.

## Coding Style & Naming Conventions

There are no formatter or linter configurations yet. Follow the language's standard formatting, use consistent indentation, and choose descriptive names that match the surrounding code. Keep modules focused and avoid introducing dependencies when the standard library is sufficient. Add formatter and lint configuration with the first implementation, and use it consistently.

## Testing Guidelines

Tests are standalone Python scripts named `*_test.py` and use plain `assert`;
JavaScript checks use `*_test.js`. Keep external APIs and LLM calls mocked.
Cover expected behavior and important failure/recovery cases.

## Commit & Pull Request Guidelines

Never add Claude (or any AI) as author or co-author: no `Co-Authored-By` trailers in commits and no “Generated with Claude Code” lines in PR descriptions.

Git history is unavailable in this checkout, so no existing commit convention can be confirmed. Use short, imperative commit subjects, optionally with a scope (for example, `docs: add setup guide`). Pull requests should explain the change and its motivation, list validation performed, link related issues when applicable, and include screenshots for visible UI changes.

## Security & Configuration

Keep credentials and machine-specific settings out of version control. Provide safe example configuration with placeholder values, and document required environment variables without publishing secrets.
