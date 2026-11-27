"""Build a standalone Windows executable bundle and portable ZIP using PyInstaller."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ochawan.version import APP_VERSION  # noqa: E402


def _copy_distribution_docs(dist_dir):
    shutil.copy2(ROOT / "build" / "README.txt", dist_dir / "README.txt")
    shutil.copy2(ROOT / "LICENSE", dist_dir / "LICENSE.txt")


def _write_sha256(file_path):
    h = hashlib.sha256()
    with file_path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(chunk)
    sha_path = file_path.with_name(file_path.name + ".sha256")
    sha_path.write_text("%s  %s\n" % (h.hexdigest(), file_path.name), encoding="utf-8")
    return sha_path


def _create_portable_zip(dist_dir, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / ("OchawanAccount-%s-win64.zip" % APP_VERSION)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for file_path in sorted(dist_dir.rglob("*")):
            if file_path.is_file():
                arcname = Path("OchawanAccount") / file_path.relative_to(dist_dir)
                zf.write(file_path, arcname.as_posix())
    return zip_path


def main():
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        "OchawanAccount",
        "--icon",
        str(ROOT / "ochawan" / "favicon.ico"),
        "--version-file",
        str(ROOT / "build" / "version_info.txt"),
        "--add-data",
        "%s;ochawan/assets" % (ROOT / "ochawan" / "assets"),
        "--add-data",
        "%s;ochawan/images" % (ROOT / "ochawan" / "images"),
        "--add-data",
        "%s;ochawan" % (ROOT / "ochawan" / "favicon.ico"),
        str(ROOT / "run_app.py"),
    ]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    dist_dir = ROOT / "dist" / "OchawanAccount"
    _copy_distribution_docs(dist_dir)
    zip_path = _create_portable_zip(dist_dir, ROOT / "Release")
    sha_path = _write_sha256(zip_path)

    print("Build finished:", dist_dir / "OchawanAccount.exe")
    print("Portable ZIP  :", zip_path)
    print("SHA-256       :", sha_path)


if __name__ == "__main__":
    main()
