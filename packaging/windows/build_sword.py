"""Compile Bible's existing SWORD source and binding with the Windows UCRT toolchain."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    """Use the Flatpak source pins and link the existing binding to native Windows SWORD."""
    destination = Path(sys.argv[1]).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location("inputs", ROOT / "packaging/linux/stage.py")
    assert spec and spec.loader
    inputs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inputs)
    module = inputs.manifest()["sword"]
    with TemporaryDirectory(prefix="bible-sword-") as temporary:
        work = Path(temporary)
        source = work / "source"
        cache = destination / "upstream"
        for entry in module["sources"]:
            if entry["type"] == "archive":
                inputs.checked_file(cache, entry, fetch=True)
        inputs.prepare(module, cache, source)
        subprocess.run(
            ["patch", "--batch", "-p1", "-i", ROOT / "packaging/windows/sword-win32.patch"],
            cwd=source,
            check=True,
        )
        wrapper = work / "Sword.cxx"
        subprocess.run(
            [
                "swig",
                "-w451,402",
                "-shadow",
                "-c++",
                "-python",
                f"-I{source / 'bindings/swig'}",
                f"-I{source / 'include'}",
                "-outdir",
                destination,
                "-o",
                wrapper,
                source / "bindings/swig/sword.i",
            ],
            check=True,
        )
        with (source / "CMakeLists.txt").open("a", encoding="utf-8") as cmake:
            cmake.write(f'''
find_package(Python3 REQUIRED COMPONENTS Interpreter Development.Module)
target_compile_definitions(sword_static PRIVATE FTPLIB_STATIC)
target_link_libraries(sword_static ws2_32)
add_library(_Sword MODULE "{wrapper.as_posix()}")
target_include_directories(_Sword PRIVATE "${{CMAKE_CURRENT_SOURCE_DIR}}/bindings/swig")
target_link_libraries(_Sword PRIVATE sword_static Python3::Module)
target_link_options(_Sword PRIVATE -Wl,--export-all-symbols)
set_target_properties(_Sword PROPERTIES PREFIX "" SUFFIX ".pyd")
''')
        build = work / "build"
        subprocess.run(
            [
                "cmake",
                "-S",
                source,
                "-B",
                build,
                "-G",
                "Ninja",
                *module["config-opts"],
                "-DCMAKE_BUILD_TYPE=Release",
                "-DLIBSWORD_LIBRARY_TYPE=Static",
                "-DCROSS_COMPILE_MINGW32=ON",
                f"-DPython3_EXECUTABLE={sys.executable}",
            ],
            check=True,
        )
        subprocess.run(
            ["cmake", "--build", build, "--parallel", "3", "--target", "_Sword", "osis2mod"],
            check=True,
        )
        shutil.copyfile(build / "_Sword.pyd", destination / "_Sword.pyd")
        shutil.copyfile(build / "utilities/osis2mod.exe", destination / "osis2mod.exe")
    (destination / "SOURCE_COMMIT").write_text(
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True)
    )


if __name__ == "__main__":
    main()
