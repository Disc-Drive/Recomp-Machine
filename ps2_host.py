"""Configure PS2 host tools without FetchContent Ninja sub-builds."""
from pathlib import Path

# A new build directory avoids stale manifests left by the legacy sub-build.
HOST_DIRECTORY = "h2"

def configure_command(root):
    root = Path(root)
    return ["cmake","-S",str(root),"-B",str(root/HOST_DIRECTORY),"-G","Ninja",
        "-DCMAKE_BUILD_TYPE=Release","-DCMAKE_C_COMPILER=clang","-DCMAKE_CXX_COMPILER=clang++",
        "-DCMAKE_POLICY_DEFAULT_CMP0168=NEW",
        "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
        "-DCMAKE_SUPPRESS_REGENERATION=ON",
        "-DPS2X_BUILD_RECOMP=ON","-DPS2X_BUILD_ANALYZER=ON","-DPS2X_BUILD_RUNTIME=OFF",
        "-DPS2X_BUILD_TEST=OFF","-DPS2X_BUILD_STUDIO=OFF","-DPS2X_ENABLE_LTO=OFF"]

def build_command(root):
    return ["cmake","--build",str(Path(root)/HOST_DIRECTORY),"--target",
        "ps2_analyzer","ps2_recomp","--parallel","4"]
