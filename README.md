# AI Agent Harness

**A local AI coding assistant that runs in your terminal.**

By **Jase Estrin**

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![Textual](https://img.shields.io/badge/UI-Textual-5A4FCF)
![Ollama](https://img.shields.io/badge/Runs%20on-Ollama-000000?logo=ollama&logoColor=white)
![Model](https://img.shields.io/badge/Model-Qwen3--Coder%2030B-6E56CF)

---

## Overview

- Agent runs locally off computer (Ollama), built for **Qwen3-coder:30b**, with ability to switch to other Qwen models installed on the computer.
- Terminal app built in **Textual**.

## What is the agent for?

The agent will help with writing code.

When pointed to a specific directory (using any programming language), the agent will be able to:

- **Find and fix errors:** Scan the program for errors, and present the user with the changes it looks to make and make them for the user by editing the file only after the action is approved.
- **Summarize code:** Summarize the functionality of specific files or chunks of code selected by the user in the context of the rest of the program.
- **Format code:** Upon request, automatically format code according to the particular language's style guide (ex: PEP 8 for Python code).
- **Run tests:** Upon request, using the context of the rest of the program, run tests on code specified by the user without actually changing the source code and compiling a report of what succeeded and what failed.
- **Suggest features:** Provide recommendations for what feature should be added next according to the context of the program.

## Important limitations

> [!IMPORTANT]
> - The agent **MUST NOT** be able to read or edit files outside of the project directory it is allowed to look at.
> - The agent **MUST NOT** be able to edit a file without the exact changes it is planning to make being confirmed by the user.
> - The agent **MUST NOT** use non-existent tools, or mismatched tools (ex: `cargo check` in a Python file).

## Functionality

- Model should be preloaded when the Textual window is opened, and should be loaded before the user can pass a prompt.
- Model should be straightforward. No optimism, no emojis, no bias.

## Tools

### Read-only

| Tool | Description |
| --- | --- |
| `read_file` | Allows the agent to read the contents of any file in its working directory. If the file is too large to process, the agent can read chunks of the file according to `start_line` and `end_line` variables. The agent can detect whether the file contains text and is readable, or if it is a directory or a binary file and not legible. |
| `list_directory` | Allows the agent to look through the file tree of its working directory. Can list files (and their sizes) and read their contents with `read_file`. Filters out useless files like `.venv`, `.git`, etc. Cannot look at files outside of the project directory, or follow links outside of the project directory. |
| `search_files` | Allows the agent to search for instances of a specified phrase throughout the project. Ignores directories and useless files. Returns file name, location of the phrase's usage in the file, and context. Truncates when a given phrase is found many times. |
| `read_docs` | Allows the agent to detect libraries installed in the project folder, and read their documentation to use as reference for writing code in the project while staying offline. Only Python and Rust support implemented thus far. |

### Write (requires approval)

| Tool | Description |
| --- | --- |
| `commands` | Allows the model to execute bash commands on the user's system. The user is required to approve/deny any commands the model wants to run before they are executed. |
| `create_file` | Allows the model to create a file in the project, with the user's permission. |
| `edit_file` | Allows the model to edit any file in the project, with the user's permission. |

## Roadmap

- [ ] Settings menu that allows the user to modify static vars in `config.py` from the Textual app.
- [ ] Improved UI: custom icons, improved palette and formatting.
- [ ] Smoother text streaming and animated status indicators.
- [ ] Thinking toggle: a keybind to turn the model's reasoning on or off per message.
- [ ] LLM routing: a tool that will allow the harness to select the cheapest model based on the context of the user's message.
- [ ] Project notes file (`AGENTS.md`): per-project facts and conventions loaded into the agent's instructions.
- [ ] Save and resume conversations.
- [ ] Move config and the system prompt to `~/.config`, so the harness can be used from any folder.
- [ ] `read_docs` support for more languages (JavaScript/TypeScript, Go, C/C++).