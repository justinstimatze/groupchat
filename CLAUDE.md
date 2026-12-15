# groupchat

An MCP server that lets Claude drop a reaction meme into the terminal unprompted.

- What Claude reads lives in `meme_server.py`: `_INSTRUCTIONS` says when to look
  for a moment, the `drop_meme` description says what makes a good or bad drop,
  and `list_memes` returns the roster. Change the wording there and log it in
  `PROMPT-CHANGES.md`. Nothing is installed into the user's `CLAUDE.md`.
- `memes.json` is the roster. Add one with `meme --add <url>` (interactive).
- Run `python3 tests/test_server.py` under an environment with `mcp>=2,<3`, plus
  `ruff check . meme` and `ruff format --check . meme`, as CI does.
- A benchmark number is tied to the roster it ran on. Quote the latest run first.
