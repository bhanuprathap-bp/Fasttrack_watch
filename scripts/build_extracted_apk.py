import argparse
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_ROOTS = {".git", ".github", "build", "dist", "scripts"}
EXCLUDED_FILES = {"README.md"}
DEBUG_ALIAS = "androiddebugkey"
DEBUG_PASSWORD = "android"


def fail(message):
    raise SystemExit(message)


def run(command):
    subprocess.run([str(part) for part in command], check=True)


def build_tools_directory():
    configured = os.environ.get("ANDROID_BUILD_TOOLS")
    if configured:
        candidate = Path(configured)
        if candidate.is_dir():
            return candidate

    sdk_root = os.environ.get("ANDROID_SDK_ROOT") or os.environ.get("ANDROID_HOME")
    if sdk_root:
        build_tools = Path(sdk_root) / "build-tools"
        candidates = [path for path in build_tools.iterdir() if path.is_dir()] if build_tools.is_dir() else []
        candidates.sort(
            key=lambda path: tuple(int(part) for part in re.findall(r"\d+", path.name)),
            reverse=True,
        )
        for candidate in candidates:
            apksigner_name = "apksigner.bat" if os.name == "nt" else "apksigner"
            if (candidate / apksigner_name).is_file():
                return candidate

    fail("Android SDK build-tools not found; set ANDROID_SDK_ROOT or ANDROID_BUILD_TOOLS.")


def source_files():
    paths = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if relative.parts[0] in EXCLUDED_ROOTS or path.name in EXCLUDED_FILES:
            continue
        if path.suffix.lower() in {".apk", ".aab", ".keystore"}:
            continue
        paths.append(path)
    return sorted(paths)


def validate_payload(files):
    by_name = {path.relative_to(ROOT).as_posix(): path for path in files}
    for name, header in (
        ("AndroidManifest.xml", b"\x03\x00\x08\x00"),
        ("resources.arsc", b"\x02\x00\x0c\x00"),
    ):
        path = by_name.get(name)
        if path is None or not path.read_bytes().startswith(header):
            fail(f"{name} is missing or has an invalid binary header.")

    dex_files = [
        path
        for path in files
        if re.fullmatch(r"classes\d*\.dex", path.name)
    ]
    if not dex_files:
        fail("No classes*.dex files found.")

    for path in dex_files:
        magic = path.read_bytes()[:8]
        if (
            len(magic) != 8
            or magic[:4] != b"dex\n"
            or not magic[4:7].isdigit()
            or magic[7] != 0
        ):
            fail(f"{path.relative_to(ROOT)} has an invalid DEX header.")


def stored_entry(relative):
    return (
        re.fullmatch(r"classes\d*\.dex", relative.name) is not None
        or relative.as_posix() == "resources.arsc"
        or relative.suffix.lower() == ".so"
    )


def create_unsigned_apk(files, output):
    with zipfile.ZipFile(output, "w", allowZip64=True) as archive:
        for path in files:
            relative = path.relative_to(ROOT)
            compression = (
                zipfile.ZIP_STORED if stored_entry(relative) else zipfile.ZIP_DEFLATED
            )
            archive.write(path, relative.as_posix(), compress_type=compression)


def main():
    parser = argparse.ArgumentParser(
        description="Package and debug-sign the extracted Android APK files."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build" / "Fasttrack_watch-debug.apk",
    )
    parser.add_argument(
        "--keystore",
        type=Path,
        default=Path(
            os.environ.get(
                "FASTTRACK_DEBUG_KEYSTORE",
                ROOT / "build" / "fasttrack-debug.keystore",
            )
        ),
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="Install the signed APK on a connected device using adb.",
    )
    args = parser.parse_args()

    files = source_files()
    validate_payload(files)

    build_tools = build_tools_directory()
    zipalign = build_tools / ("zipalign.exe" if os.name == "nt" else "zipalign")
    apksigner = build_tools / ("apksigner.bat" if os.name == "nt" else "apksigner")
    keytool = shutil.which("keytool")
    if not zipalign.is_file() or not apksigner.is_file():
        fail(f"zipalign or apksigner not found in {build_tools}.")
    if not keytool:
        fail("Java 17 is required; ensure keytool is on PATH.")

    args.output = args.output.resolve()
    args.keystore = args.keystore.resolve()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.keystore.parent.mkdir(parents=True, exist_ok=True)

    if not args.keystore.exists():
        run(
            [
                keytool,
                "-genkeypair",
                "-keystore",
                args.keystore,
                "-storepass",
                DEBUG_PASSWORD,
                "-alias",
                DEBUG_ALIAS,
                "-keypass",
                DEBUG_PASSWORD,
                "-keyalg",
                "RSA",
                "-keysize",
                "2048",
                "-validity",
                "10000",
                "-dname",
                "CN=Fasttrack Watch Debug,O=Local Testing,C=US",
            ]
        )

    with tempfile.TemporaryDirectory() as temporary_directory:
        unsigned = Path(temporary_directory) / "unsigned.apk"
        aligned = Path(temporary_directory) / "aligned.apk"
        create_unsigned_apk(files, unsigned)
        run([zipalign, "-f", "-p", "4", unsigned, aligned])
        run(
            [
                apksigner,
                "sign",
                "--ks",
                args.keystore,
                "--ks-key-alias",
                DEBUG_ALIAS,
                "--ks-pass",
                f"pass:{DEBUG_PASSWORD}",
                "--key-pass",
                f"pass:{DEBUG_PASSWORD}",
                "--out",
                args.output,
                aligned,
            ]
        )

    run([apksigner, "verify", "--verbose", args.output])
    print(f"Built signed test APK: {args.output}")

    if args.install:
        adb = shutil.which("adb")
        if not adb:
            fail("adb was not found on PATH.")
        run([adb, "install", "-r", args.output])


if __name__ == "__main__":
    main()
