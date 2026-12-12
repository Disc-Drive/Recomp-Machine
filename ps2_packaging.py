"""PS2 Android packaging configuration for the pinned upstream runtime."""
from pathlib import Path

DESKTOP_SETTINGS = "CMakeSettings.json"
RAYLIB_CMAKE = "cmake/LibraryConfigurations.cmake"
OBJECT_PATH_LIMIT = 200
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

def gradle_arguments(cache, staging):
    sources = tuple("-P" + prop + "=" + (Path(cache)/name).resolve().as_posix()
                    for name, _, _, _, prop in SOURCES)
    return (*sources, "-Pps2xNativeDir=" + Path(staging).resolve().as_posix())

def patch_raylib(source):
    """Compile the original NDK glue from the local binary directory.

    CMake otherwise encodes the full external SDK path in its object path.
    configure_file preserves the original source bytes and tracks changes.
    """
    anchor = "    list(APPEND raylib_sources ${ANDROID_NDK}/sources/android/native_app_glue/android_native_app_glue.c)"
    replacement = (
        '    configure_file("${ANDROID_NDK}/sources/android/native_app_glue/android_native_app_glue.c"\n'
        '                   "${CMAKE_CURRENT_BINARY_DIR}/android_native_app_glue.c" COPYONLY)\n'
        '    list(APPEND raylib_sources "${CMAKE_CURRENT_BINARY_DIR}/android_native_app_glue.c")'
    )
    if source.count(anchor) != 1:
        raise RuntimeError("Pinned raylib Android source layout changed")
    return source.replace(anchor, replacement, 1)

def patch_gradle(source):
    anchor = "                        '-DANDROID_CPP_FEATURES=rtti exceptions',"
    if source.count(anchor) != 1:
        raise RuntimeError("Pinned Android CMake argument layout changed")
    extra = [
        '                        "-DFETCHCONTENT_SOURCE_DIR_RAYLIB=${project.property(\'ps2xRaylibDir\')}",',
        '                        "-DFETCHCONTENT_SOURCE_DIR_SSE2NEON=${project.property(\'ps2xNeonDir\')}",',
    ]
    extra.append("                        '-DCMAKE_OBJECT_PATH_MAX=" + str(OBJECT_PATH_LIMIT) + "',")
    result = source.replace(anchor, "\n".join(extra + [anchor]), 1)
    staging_anchor = "            path '../../CMakeLists.txt'"
    if result.count(staging_anchor) != 1:
        raise RuntimeError("Pinned Android build staging layout changed")
    return result.replace(staging_anchor,
        staging_anchor + "\n            buildStagingDirectory file(project.property('ps2xNativeDir'))", 1)
