"""Configure PS2 host tools without FetchContent Ninja sub-builds."""
from pathlib import Path

# A new build directory avoids stale manifests left by the legacy sub-build.
HOST_DIRECTORY = "h3"
HOST_CMAKE = "ps2xRecomp/CMakeLists.txt"


def dependency_environment(base):
    """Enable Git long paths for this operation and its child processes only."""
    env = dict(base)
    index = int(env.get("GIT_CONFIG_COUNT", "0"))
    if index < 0:
        raise ValueError("Invalid inherited Git configuration")
    env["GIT_CONFIG_COUNT"] = str(index + 1)
    env["GIT_CONFIG_KEY_" + str(index)] = "core.longpaths"
    env["GIT_CONFIG_VALUE_" + str(index)] = "true"
    return env


def dependency_source(source):
    """toml11 tests and docs are not part of the PS2 host tool build."""
    original = "    GIT_TAG v4.4.0\n)"
    replacement = "    GIT_TAG v4.4.0\n    GIT_SUBMODULES \"\"\n    GIT_SUBMODULES_RECURSE FALSE\n    GIT_CONFIG core.longpaths=true\n)"
    if source.count(original) != 1 or "FetchContent_Declare(\n    toml11\n" not in source:
        raise RuntimeError("Pinned toml11 declaration changed")
    return source.replace(original, replacement, 1)

def configure_command(root):
    root = Path(root)
    return ["cmake","-S",str(root),"-B",str(root/HOST_DIRECTORY),"-G","Ninja",
        "-DCMAKE_BUILD_TYPE=Release","-DCMAKE_C_COMPILER=clang","-DCMAKE_CXX_COMPILER=clang++",
        "-DCMAKE_POLICY_DEFAULT_CMP0168=NEW",
        "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
        "-DCMAKE_SUPPRESS_REGENERATION=ON",
        "-DCMAKE_POLICY_DEFAULT_CMP0097=NEW",
        "-DFETCHCONTENT_BASE_DIR="+str(root.parent/"d3"),
        "-DBUILD_TESTING=OFF",
        "-DTOML11_BUILD_TESTS=OFF","-DTOML11_BUILD_EXAMPLES=OFF",
        "-DTOML11_BUILD_TOML_TESTS=OFF",
        "-DPS2X_BUILD_RECOMP=ON","-DPS2X_BUILD_ANALYZER=ON","-DPS2X_BUILD_RUNTIME=OFF",
        "-DPS2X_BUILD_TEST=OFF","-DPS2X_BUILD_STUDIO=OFF","-DPS2X_ENABLE_LTO=OFF"]

def build_command(root):
    return ["cmake","--build",str(Path(root)/HOST_DIRECTORY),"--target",
        "ps2_analyzer","ps2_recomp","--parallel","4"]
