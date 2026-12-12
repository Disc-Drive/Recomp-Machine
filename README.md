# Recomp Machine v0.10.0

Windows 11 desktop prototype for local AI-assisted reverse engineering and native porting. It integrates existing tools rather than writing a new decompiler or compiler.

Use **Local AI & tools > Appearance** to switch between Light and Dark. Changes apply immediately and are saved automatically. Native Windows dialogs may follow the system appearance.

Ghidra analysis uses the installed Ghidra Java launcher directly, avoiding Windows batch parsing of paths with spaces and parentheses. The Check Ghidra action uses the same launcher.

The Decompile & reconstruct tab includes a resizable live analysis log and export counts. Log reads run in a separate worker, and the elapsed clock runs independently of log output. Temporary log access errors are reported without stopping progress updates. The full log is saved in the project analysis folder. Open full log opens the original file.

## Guided project workflow

The Project page is the starting point. Create or open a project, select a Windows or Android destination, choose an existing runtime project if needed, and select Start build. Build setup stores backend overrides, game configuration, runtime paths, and optional native code generation per project. Analysis, local AI, and manual commands remain available separately. The sidebar, persistent task status, Stop button, and dedicated build log work across pages.

Find existing projects computes the original file's SHA-1 locally and shows exact known revision matches from a small curated catalog and platform references. It does not download or execute arbitrary third-party repositories. For other games, consult the upstream recompiler and prepare the appropriate runtime project.

The guided Windows route for GBA without an external runtime generates native code and compares 600 frames. It does not prove full game compatibility. Other backends except PS2 use an existing CMake runtime, optionally generating code first. CMake and Gradle reuse incremental output. A project report records completed steps and artifacts. Diagnose with AI sends the build log and settings to the configured local model; it does not automatically execute model-generated commands.

### Android

Select Android or Windows and Android. For platforms other than PS2, select a trusted runtime with an existing Android Gradle wrapper, either at the project root or under android. In Settings > Android, use the installed SDK and a Gradle-compatible JDK, typically 17 or 21. If missing, Recomp Machine offers the official SDK command line tools and Temurin JDK 17 only when building Android or explicitly setting up Android. SDK license review is interactive. The setup button also installs platform tools for ADB. The build uses the runtime's Gradle configuration and assembleDebug. Gradle can provision configured SDK/NDK packages after licenses have been accepted. The runtime must already include or generate its native game code and Android host. Use upstream-specific preparation steps when required.

The APK is checked for archive integrity, an ARM64 ELF library and a valid signature using apksigner before being copied to artifacts/android. Install Android installs a selected APK over ADB. Play Windows opens the native runtime. Debug APKs use the runtime's debug signing setup; production signing remains the runtime project's responsibility. A runtime with split APKs may require its own installation command. This workflow does not automatically port unsupported games or construct missing Android runtimes.

## Native recompilation backends

Recomp Machine is platform-independent. Automatic analysis selects the GBA profile for .gba files and uses the normal Ghidra loader for other executable formats. Extract console executables or supply the appropriate loader before analyzing unsupported container formats.

The Build / recompile tab offers these external-tool adapters:

- GBA: JRickey/gba-recomp v0.4, native library generation, 600-frame differential verification, and the upstream play runtime. Windows x64 CLI is downloaded on demand and checked against upstream SHA-256. Play has interpreter fallback and cannot be treated as proof of fully native execution.
- Nintendo 64: N64Recomp with a user-selected executable and game TOML, including symbols and ROM or ELF information. A game-specific runtime remains necessary.
- PlayStation: PSXRecomp v0.3.7-alpha CLI, downloaded on demand, with a game TOML. The runtime project must be set up separately.
- Xbox 360: XenonRecomp with a user-selected executable, game TOML and ppc_context.h. A game-specific runtime remains necessary.
- Other platforms: custom commands and existing CMake runtime projects. This is not a claim of universal automatic native ports.

Generate code invokes the selected backend, not an AI rewrite. For non-GBA backends, the game TOML is authoritative; ensure it references the selected game revision. Build runtime configures and builds a pre-existing compatible CMake runtime project. Launch game runs the selected native executable without arguments; use custom commands if arguments are required.

## Batch reconstruction

Open a project, connect Bionic and select a model. On Decompile & reconstruct, Run reconstruction uses the newest analysis with exported functions or runs Ghidra first. Each function is reconstructed separately, compiled to an object with Clang, and saved under reconstruction/<analysis>/<model configuration>. Successful objects are reused on subsequent runs. Failed or uncompilable candidates remain available for review. Cancel stops the batch after the current local model response or compiler cancellation. Closing the app closes the window immediately and terminates app-owned tool processes. Local model servers and the deliberate update installer are not stopped.

This is an automated function reconstruction workflow, not a complete native port. Object compilation does not verify equivalent behavior, resolve cross-function symbols, or replace the console graphics, audio and input runtime. Existing complete decompilation projects such as pret/pokeemerald are still the fastest route to game-specific source.

## GBA analysis

GBA raw ARM now maps RAM and I/O, marks the cartridge header as data and seeds the ARM entry point. Non-returning function discovery is off by default for GBA, with Non-returning functions enabling it. The separate GBA loader profile uses the installed upstream GBALoader extension if compatible with your Ghidra version. A compatible prebuilt extension for Ghidra 12.2 has not been found, so use GBA raw ARM for 12.2. No extension is silently installed. The upstream project is https://github.com/pudii/gba-ghidra-loader.

Set Memory GB and Analysis minutes on the analysis tab. Cancel stops the analysis process and keeps exported files. The live log shows the stage and elapsed time; timeouts are identified as partial even when Ghidra exports successfully. The overall process limit is the analysis limit plus 60 minutes for export. These changes do not guarantee full game coverage or correct ARM/Thumb classification.

## Automatic dependency setup (Windows 11 x64)

The first local EXE build now downloads and configures required tools automatically before packaging. Opening the app never prompts for downloads or starts them. When an operation needs a missing supported tool, the app offers to download only the needed tools and continues after installation. You can also use **Local AI & tools → Download missing tools** and **Verify tools**. Downloads go directly to official upstream servers, with SHA-256 verification before extraction. They are cached under %LOCALAPPDATA%/RecompMachine/tools, not embedded in the EXE or stored in this GitHub repository. No administrator elevation is needed. This requires internet access and several GB of disk space initially; installed tools are reused on subsequent app updates. A failed download can be retried without redownloading completed components.

Managed tools: Ghidra 12.2 with Temurin JDK 25, LLVM-MinGW (Clang, linker, Windows headers/libraries), CMake, Ninja, GitHub CLI and MinGit. Existing compatible JDKs are reused. The managed Ghidra/JDK pairing is fixed; other tools resolve a stable upstream release at install time. The installer refuses packages lacking an upstream digest. Ghidra is configured automatically, and tool paths are applied only to Recomp Machine and its subprocesses. A manually selected Ghidra folder is still supported. CMake uses Ninja and Clang by default.

The local model server remains your existing Bionic installation; the application does not download models or configure cloud AI. Python is embedded in the packaged EXE. For admin-side EXE building only, use **Updates / Admin → Install build Python** (Windows Package Manager) if Python is missing. The initial EXE build launcher offers to install Python 3.13 via Windows Package Manager if a suitable Python is missing; if winget is unavailable, Python must be installed manually. GitHub login is still required for the private repository. A developer may bypass tool setup using `py -3 build_windows.py --skip-tool-setup`, but normal builds include it.

## First executable (Windows 11)

1. Download the main branch (Code > Download ZIP), then extract it. Or clone the repository.
2. Double-click **Build Windows EXE.cmd**. If Python is missing, accept the Windows Package Manager setup prompt (requires winget). It installs pinned free PyInstaller into a local virtual environment, runs unit tests, packages the app and smoke-tests its GUI. No GitHub Actions is used. Build output opens in Explorer at dist.
3. Copy dist/RecompMachine.exe to a writable folder such as Documents/Recomp Machine. Double-click it. No Python install is required to run that executable. Windows SmartScreen may warn because the prototype is not Authenticode-signed. Do not bypass warnings for binaries you do not trust.

The first release must be published from a clean synchronized Git checkout, not a ZIP, because the release manifest records its source commit.

## Updates / Admin

Git and GitHub CLI are automatically installed by dependency setup, and GitHub CLI is required for private-repository downloads. Python is only needed for building releases.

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
5. Run Ghidra analysis when ready. If Ghidra or Java is missing, accept the download prompt, or use Download missing tools in Local AI & tools.
6. Create a project in a new or empty folder, select your legally obtained game binary, then use Decompile & reconstruct > Run Ghidra analysis. GBA raw ARM is an experimental preset; use Auto for recognized executable formats, or Custom raw with the correct Ghidra language ID and load address.
7. Select a function from the exported list, ask local AI to reconstruct it, edit the result, and save it as a new C/C++ file. Existing files are not overwritten. Choose a new filename for subsequent revisions.
8. Use the managed LLVM-MinGW compiler, CMake and Ninja installed by dependency setup. Use the Build tab to compile a source file or invoke a configured external recompiler. Build output is stored locally. Send build diagnostics to the local AI for a revised proposal, then review and save a revision.

## Scope and limitations

- A native Windows desktop GUI built with Python's existing Tk/ttk framework. No paid dependencies.
- Local OpenAI-compatible model discovery and chat-completions API; optional in-memory token; no cloud fallback. Only loopback endpoints are accepted. Local server model selection still determines where inference actually runs.
- Real headless Ghidra import and per-function C-like export. GBA recognition is experimental: raw ROMs need correct code/data boundaries, entry points, memory mapping and ARM/Thumb analysis; not all functions may be detected. No console-specific asset extractors or complete runtimes are bundled.
- Project persistence, independent analysis runs, source files, compiler output, manual review and explicit command execution.
- Generic user-configured external recompiler support through argument arrays. See the supported adapters above. No claim that an arbitrary game is portable yet.
- Ghidra output is not automatically compilable original source. AI output can be incorrect. Build success does not establish behavioral equivalence.
- No unattended AI shell access, automatic source overwrites or unlimited repair loops. Work happens on the PC. API calls have configurable output and timeout limits; tool runs have a 30-minute limit. The GUI remains responsive during work.
- Portable EXE build and GUI release management are implemented; Windows end-to-end validation and the first published executable are still pending. Source launcher and release builds require Python; packaged users do not. No CI runs are configured.

## Local testing

From the repo folder run: py -3 -m unittest discover -s tests -v

For a first end-to-end test, use a small legally available homebrew executable or ROM, configure Ghidra and the local model, export a function, reconstruct a standalone C function, save and compile it to an object with Clang. Verify the code and behavior separately.

## Storage / GitHub Actions

No GitHub Actions workflow is included. Do not commit ROMs, game assets, Ghidra projects, downloaded models, dependency binaries or generated build products. Keep workspaces outside the repository. Builds are local, with no Actions artifacts or paid inference required by the app.

Third-party tools retain their own licenses. This repository does not distribute their binaries or game assets.

For Pokémon Emerald, use a matching build of the existing pret/pokeemerald project as a reference for function coverage and names. Compare the ROM revision and symbol addresses before using it as ground truth. Recomp Machine does not yet import that project's symbol map or verify equivalent behavior automatically.

### Startup diagnostics

Start Recomp Machine.cmd displays startup stages before the GUI appears. Source validation remains part of executable packaging rather than every app launch. Tool detection runs in a separate worker after the window is created. If startup stalls, `%LOCALAPPDATA%/RecompMachine/startup.log` records the last stage and a stack trace every 20 seconds until the window is ready.

## Output reports

Open Output report from the project page or status bar at any time, including while a task is running. Analysis, reconstruction and native builds open it on completion or failure. The report includes the current operation, task history, detected platform, build targets, managed tool versions, game identity, build metadata, analysis timings and grouped errors, compiler failure examples and bounded log excerpts. Select the observed result, add notes, then copy or save the text. Collection runs in the background, does not execute external tools, and does not send anything automatically. ROM contents, BIOS files, source files and API tokens are not intentionally included. Common credentials and local paths are redacted where possible; review all text before sharing.

## Experimental PS2 builds for Windows and Android

1. Open your PS2 ISO project. Leave the runtime fields empty and use Automatic.
2. Choose Windows, Android or Windows and Android. Select **Start build**.
3. For Windows, choose **Play Windows**. Keep the executable beside its game data directory. This initial Windows runner disables FFmpeg video decoding.
4. For Android, install the signed APK from `artifacts/android`. Open the rebuilt APK, tap **Import ISO**, choose your original PS2 ISO on the device, then tap **Play** after import. Keep the app open while it extracts the game files. Allow extra free space roughly the size of the game. The APK imports the selected disc without matching its game ID or hash. Play reads BOOT2 from SYSTEM.CNF. The compiled game code remains specific to the build input. Only local, seekable ISO9660 images with 2048-byte sectors are supported. For an extracted disc, use **Import game folder**.
5. If the game stops, use **Share runtime report** on Android. On Windows check `.recomp-trap.txt` beside the EXE. A recorded address identifies the first executed unsupported instruction captured during that run.

Output names use the input stem, for example `Yakuza Recomp.apk`. Rebuilding replaces the verified output. Additional APK variants get numbered suffixes. The original ISO stays unchanged. Allow enough space for extracted disc data on both devices.

Automatic PS2 ISO analysis extracts the BOOT2 executable before starting Ghidra. Batch reconstruction checks the executable digest before reusing exports. The native build uses PS2Recomp directly. **PS2 instruction report** lists generated exception sites even on cached builds. Static sites can include unreachable code. Existing matching Ghidra exports may add context when a function entry matches an instruction address.

### Bionic and live PS2 sessions

1. In **Local AI & tools**, select the Bionic endpoint and a loaded model. Use **Test inference** and save settings.
2. Rebuild each game once with version 0.10.0. Use the built-in PS2 workflow with empty runtime fields.
3. On Windows, **Play Windows** starts the monitor when a model is selected. For Android, install the new debug APK, connect one authorized device over USB and choose **Live Android** in the desktop project. Tap **Play** on the device. Use **Stop** on the PC to end Android monitoring. The Android game can run independently.
4. **Compatibility history** shows recent build outcomes, live trials, faults and model suggestions for the game. A missing model does not prevent ordinary builds.

The model runs on the PC. The USB connection reads small numeric samples and fault records from the debug app's private files and returns an interpreter batch size. No inference token is included in the APK. The Android monitor uses the platform tools from the selected SDK. It requires a device that allows the debug app's private files to be accessed with run-as.

The controller measures interpreter work, sampled program counters and guest vertical sync. During sustained interpreter activity, Bionic can try 8, 16, 32 or 64 instructions per dispatch. The default is 32. Each trial compares two windows of five samples. The controller requires a 5 percent throughput gain, continued guest progress and at most a 5 percent decline in guest sync rate. It restores the default on failure or significant later regression. A disconnected controller's setting expires after six further sample intervals. Short bursts of interpreted code may never trigger a trial. These measurements do not establish that the game is rendering correctly.

### Automatic testing and repair

Each managed PS2 build compiles and runs a host test of dispatch, branch delay slots, floating-point transfer and packed vector addition with the pinned runtime headers. Both targets use PS2Recomp's memory and hardware services. The build reads 44 two-register vector operations from its translator and calls the corresponding upstream helpers in the interpreter. A translated function that reaches a supported straight-line instruction trap can run that instruction in the interpreter and resume compiled execution. Unsupported control transfers and changed instruction bytes keep the diagnostic path.

On compiler failure, the local model can propose missing standard headers or reduce parallel jobs for memory failures. Repairs are limited to known actions, with at most three rebuilds. Failed source edits are rolled back. Successful compiler fixes can be retried for another game with the same backend revision, target and diagnostic. The local SQLite database is stored at `%LOCALAPPDATA%/RecompMachine/compatibility.sqlite3`. Live settings are specific to the game and retested on a new session.

If the interpreter encounters an unknown opcode, the live monitor can record a model diagnosis and suggested regression test. New instruction implementations still require development. The program never executes model-written shell commands or loads arbitrary model-generated native code into a game. Standalone C reconstruction remains separate.

### PS2 code loaded during gameplay

Version 0.9.2 adds an experimental CPU interpreter for missing scheduler targets inside the ELF memory ranges, including areas populated after startup. Compiled functions keep priority. The interpreter executes small groups of integer, memory and branch instructions, including branch delay slots, then returns to the scheduler. It reads live guest memory so a game can reuse the same address for different code.

Version 0.9.3 adds COP1 register transfers, single-precision arithmetic, accumulator operations, conversions, comparisons and conditional branches to the interpreter. It reuses PS2Recomp arithmetic helpers. Floating-point flags and rounding are approximate.

An initial missing-target diagnostic can still appear when a compiled function calls into dynamic code. Look for `[PS2 overlay] executing` and subsequent progress in the runtime report. Unsupported instructions stop execution and record the address and instruction word. The interpreter has partial instruction coverage and does not implement full floating-point, vector or multimedia processing. Rebuild existing games to include this runtime change.

### Android packaging details

Choose a PS2 ISO as the original game, select Android, leave runtime paths empty, and Start build. ISO inputs are treated as PS2 candidates and checked for SYSTEM.CNF and BOOT2. For a standalone PS2 ELF, explicitly choose PlayStation 2 - PS2Recomp in Build setup. The app uses the pinned upstream ran-j/PS2Recomp revision a25c97a4284aab547cbf6f50758238c8cf4ac827 and builds its analyzer and translator. It generates C++ for the game, links the upstream Android runner, and builds an ARM64 APK through Gradle 8.9. Existing exact-game function maps can be supplied as a TOML in Build setup. The fallback analyzer is experimental for stripped retail ELFs; it cannot guarantee correct function boundaries. ISO extraction uses Windows tar or bsdtar. APK output goes to artifacts/android. Install Android installs the APK, extracts and transfers the user's disc files into its app-specific directory, and launches the runtime. Standalone ELF inputs transfer only the ELF and may need additional game assets. No original disc image is embedded in the APK. PS2Recomp's graphics, VU, IOP, syscall and touch support are incomplete; successful APK packaging is not a gameplay pass. This is a new experimental integration, not a universal PS2 port builder. Actual Windows and Android builds are unverified.

PS2 host tool configuration uses CMake 3.30 or later with CMP0168 NEW to populate FetchContent directly rather than start nested Ninja builds. A new short host build directory avoids reusing failed manifests. The host build is explicitly configured on every run and automatic Ninja regeneration is disabled for that directory. The report records the last PS2 stage and recent commands. This addresses the Yakuza report from v0.8.0; the actual Windows build and Android gameplay still require testing.

PS2 host dependency setup skips toml11 documentation and test submodules, uses a shorter FetchContent directory and enables Git long paths for PS2 build processes without modifying global Git settings. A fresh host build directory avoids reusing incomplete v0.8.1 checkouts. Android builds also inherit the scoped Git setting. Existing project and ROM files remain untouched. Actual Windows/Android integration remains to be verified.

PS2 Android packaging omits the upstream desktop-only CMakeSettings.json from the managed checkout to avoid the AGP CXX1425 configuration error. The runtime uses pinned, separately fetched raylib and sse2neon source directories to avoid nested CMake dependency download builds. The successful host build and generated C++ cache from v0.8.2 are reused. Reports separately count unhandled PS2 instructions and retain recent error samples. Unhandled instructions remain a gameplay compatibility issue; successful code generation does not validate their behavior.

PS2 Android native staging now uses a short per-game cache directory and a 200-character CMake object path budget. The managed raylib build copies the original NDK native activity glue into its binary directory at CMake configuration time, preventing the SDK path from being reproduced in a deeply nested object filename. The existing generated PS2 sources and fetched dependencies are reused. Android native objects are rebuilt once in the new staging location. The fix does not modify NDK files or Windows registry settings.

PS2 Android APKs now open a game-data launcher before starting the native runtime. The APK can import the original ISO directly. Export PS2 game folder remains available as a fallback. The launcher imports disc data into app-specific storage. Select Play to launch the native process. Share runtime report exports the game process exit reason on Android 11 or newer and captured native runtime messages without ADB. This does not fix missing PS2 instruction support. Android device behavior remains untested.
