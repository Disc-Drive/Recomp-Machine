"""PS2 Android packaging configuration for the pinned upstream runtime."""
from pathlib import Path

DESKTOP_SETTINGS = "CMakeSettings.json"
# Exact revisions of the upstream runtime's Android dependencies.
SOURCES = (
    ("raylib", "https://github.com/raysan5/raylib.git",
     "c1ab645ca298a2801097931d1079b10ff7eb9df8", "CMakeLists.txt", "ps2xRaylibDir"),
    ("sse2neon", "https://github.com/DLTcollab/sse2neon.git",
     "92f6de174717aef09033ad21568d5bb9e5470404", "sse2neon.h", "ps2xNeonDir"),
)

def remove_desktop_settings(root):
    """Only called for the managed PS2Recomp checkout, never user runtimes."""
    path = Path(root) / DESKTOP_SETTINGS
    # Gradle detects this Visual Studio-only file even though it is not
    # needed by CMake. Omit it from the managed checkout; Git retains it.
    path.unlink(missing_ok=True)

def gradle_arguments(cache):
    return tuple("-P" + prop + "=" + (Path(cache)/name).resolve().as_posix()
                 for name, _, _, _, prop in SOURCES)

def patch_gradle(source):
    anchor = "                        '-DANDROID_CPP_FEATURES=rtti exceptions',"
    if source.count(anchor) != 1:
        raise RuntimeError("Pinned Android CMake argument layout changed")
    extra = [
        '                        "-DFETCHCONTENT_SOURCE_DIR_RAYLIB=${project.property(\'ps2xRaylibDir\')}",',
        '                        "-DFETCHCONTENT_SOURCE_DIR_SSE2NEON=${project.property(\'ps2xNeonDir\')}",',
    ]
    return source.replace(anchor, "\n".join(extra + [anchor]), 1)
