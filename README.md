# Recomp Machine — v0.2.0

Windows 11 desktop prototype for local AI-assisted reverse engineering and native porting. It integrates existing tools rather than writing a new decompiler or compiler.

## First executable (Windows 11)

1. Install Python 3.11+ from https://www.python.org/downloads/windows/ with the Python launcher and Tcl/Tk.
2. Download the main branch (Code > Download ZIP), then extract it. Or clone the repository.
3. Double-click **Build Windows EXE.cmd**. It installs pinned free PyInstaller into a local virtual environment, runs unit tests, packages the app and smoke-tests its GUI. No GitHub Actions is used. Build output opens in Explorer at dist.
4. Copy dist/RecompMachine.exe to a writable folder such as Documents/Recomp Machine. Double-click it. No Python install is required to run that executable. Windows SmartScreen may warn because the prototype is not Authenticode-signed. Do not bypass warnings for binaries you do not trust.

The first release must be published from a clean synchronized Git checkout, not a ZIP, because the release manifest records its source commit.

## Updates / Admin

Install Git for Windows (https://git-scm.com/download/win) and GitHub CLI (https://cli.github.com/) for release management. GitHub CLI is also required for private-repository update downloads. Restart the app after installing these tools so PATH is current.

- Open **Updates / Admin**, click **Sign in with GitHub**, complete authentication in the separate console/browser, then click **Check access**. Existing gh authentication works too. No token is stored by Recomp Machine.
- With GitHub ADMIN or MAINTAIN permission, click **Pull latest source**. This uses a dedicated clean checkout in %LOCALAPPDATA%/RecompMachine/release-source and sets up gh as the Git credential helper (with confirmation). It will not discard local changes.
- Click **Build EXE + run tests**. The version is taken from the synchronized source, not edited separately in the GUI. The build includes a GUI startup smoke test and emits a SHA-256 manifest tied to the Git commit.
- Enter release notes and click **Publish update**. The app uploads RecompMachine.exe and release-manifest.json directly to GitHub Releases. It refuses existing tags, stale source or mismatched checksums. Each subsequent release requires incrementing VERSION in core.py on main and rebuilding. No GitHub Actions or artifact storage is used.
- On an installed EXE, sign in to GitHub CLI (read permission suffices), click **Check for updates**, then **Download & install**. Only a newer stable version is offered. It downloads exact assets from this private repo, checks the manifest and SHA-256, asks for confirmation, closes the app, swaps the executable using Windows PowerShell, preserves the previous EXE, and restarts. Projects/settings are stored separately.
- **Roll back previous EXE** swaps the previous local executable back. If startup fails entirely, close the app and manually restore the adjacent .previous.exe file. Update errors are recorded in %LOCALAPPDATA%/RecompMachine/update.log.

Checksums detect corruption or mismatches; they are not independent publisher signatures. You must trust the GitHub repository and authenticated release account. EXEs are unsigned. Keep the application in a writable directory, and close other running copies before updating. The release/update path has not yet been exercised on Windows. The local build smoke test does not test live GitHub release publishing or Bionic/Ghidra.

## Quick start (Windows 11, source alternative)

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
- Portable EXE build and GUI release management are implemented; Windows end-to-end validation and the first published executable are still pending. Source launcher and release builds require Python; packaged users do not. No CI runs are configured.

## Local testing

From the repo folder run: py -3 -m unittest discover -s tests -v

For a first end-to-end test, use a small legally available homebrew executable or ROM, configure Ghidra and the local model, export a function, reconstruct a standalone C function, save and compile it to an object with Clang. Verify the code and behavior separately.

## Storage / GitHub Actions

No GitHub Actions workflow is included. Do not commit ROMs, game assets, Ghidra projects, downloaded models, dependency binaries or generated build products. Keep workspaces outside the repository. Builds are local, with no Actions artifacts or paid inference required by the app.

Third-party tools retain their own licenses. This repository does not distribute their binaries or game assets.
