"""Build the walk's compiled half (native/walk, Rust) and put it where the app looks for it: app/native/.

    python scripts/build_walk.py

Needs Rust 1.78 or later (rustup.rs; made with 1.99) and a C compiler (on Windows the Visual Studio Build Tools, which Rust asks for
itself). The versions of what it is made of are fixed in native/walk/Cargo.lock. Without it Generate writes the same
files, in Python. The built file is not for the repository."""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    sys.path.insert(0, ROOT)
    from app import walk_native
    crate, to = os.path.join(ROOT, "native", "walk"), walk_native.path()
    subprocess.run(["cargo", "build", "--release", "--locked"], cwd=crate, check=True)
    os.makedirs(os.path.dirname(to), exist_ok=True)
    shutil.copyfile(os.path.join(crate, "target", "release", os.path.basename(to)), to)
    print(to)


if __name__ == "__main__":
    main()
