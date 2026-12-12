# Recomp Machine — v0.1.0

Windows 11 desktop prototype for local AI-assisted reverse engineering and native porting. It integrates existing tools rather than writing a new decompiler or compiler.

## Quick start (Windows 11)

1. Install Python 3.11+ for Windows from https://www.python.org/downloads/windows/ (include Tcl/Tk and the Python launcher).
2. In GitHub, download the repository via Code > Download ZIP (or clone using Git). Extract it to a normal local folder.
3. Double-click **Start Recomp Machine.cmd**. No pip dependencies, cloud credentials, GitHub Actions or remote builds are required.
4. In Bionic, open Settings > Local Model API (may be under Local Models). Enable the server and select a local model. Copy the server URL shown. In Recomp Machine, open Local AI & tools, enter the URL (typically http://127.0.0.1:1234/v1 or :1235/v1), enter the token if required, List models, choose the model, and Test inference. Other local OpenAI-compatible servers are supported, including Ollama.
5. Install the free Ghidra release from https://github.com/NationalSecurityAgency/ghidra/releases and the JDK required by that release. Extract Ghidra, select its folder under Local AI & tools and Check Ghidra. That check finds the launcher; the real analysis tests Java/Ghidra.
6. Create a project in a new or empty folder, select your legally obtained game binary, then use Decompile & reconstruct > Run Ghidra analysis. GBA raw ARM is an experimental preset; use Auto for recognized executable formats, or Custom raw with the correct Ghidra language ID and load address.
7. Select a function from the exported list, ask local AI to reconstruct it, edit the result, and save it as a new C/C++ file. Existing files are not overwritten. Choose a new filename for subsequent revisions.
8. Install a free native compiler such as LLVM/Clang (https://github.com/llvm/llvm-project/releases), or CMake (https://cmake.org/download/) plus a compatible compiler, and ensure the tools are on PATH. Use the Build tab to compile a source file or invoke a configured external recompiler. Build output is stored locally. Send build diagnostics to the local AI for a revised proposal, then review and save a revision.

## Scope and limitations

- A native Windows desktop GUI built with Python's existing Tk/ttk framework. No paid dependencies.
- Local OpenAI-compatible model discovery and chat-completions API; optional in-memory token; no cloud fallback. Only loopback endpoints are accepted. Local server model selection still determines where inference actually runs.
- Real headless Ghidra import and per-function C-like export. GBA recognition is experimental: raw ROMs need correct code/data boundaries, entry points, memory mapping and ARM/Thumb analysis; not all functions may be detected. No console-specific asset extractors or complete runtimes are bundled.
- Project persistence, independent analysis runs, source files, compiler output, manual review and explicit command execution.
- Generic user-configured external recompiler support through argument arrays. No dedicated N64Recomp/GBARecomp adapters yet; you must supply a valid config and toolchain. No claim that an arbitrary game is portable yet.
- Ghidra output is not automatically compilable original source. AI output can be incorrect. Build success does not establish behavioral equivalence.
- No unattended AI shell access, automatic source overwrites or unlimited repair loops. Work happens on the PC. API calls have configurable output and timeout limits; tool runs have a 30-minute limit. The GUI remains responsive during work.
- No packaged executable or Windows end-to-end validation yet. Source launcher requires Python. No release artifacts or CI runs are configured.

## Local testing

From the repo folder run: py -3 -m unittest discover -s tests -v

For a first end-to-end test, use a small legally available homebrew executable or ROM, configure Ghidra and the local model, export a function, reconstruct a standalone C function, save and compile it to an object with Clang. Verify the code and behavior separately.

## Storage / GitHub Actions

No GitHub Actions workflow is included. Do not commit ROMs, game assets, Ghidra projects, downloaded models, dependency binaries or generated build products. Keep workspaces outside the repository. Builds are local, with no Actions artifacts or paid inference required by the app.

Third-party tools retain their own licenses. This repository does not distribute their binaries or game assets.
