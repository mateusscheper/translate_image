"""
Setup script for Translate Screenshot.

Usage:
    python setup.py --build   Install dependencies and build the executable
    python setup.py --dev     Kill running app, build and launch
    python setup.py           Show available options
"""

import subprocess
import sys
import os
import shutil

APP_NAME = "TranslateScreenshot"
ENTRY = "main.py"
ICON = "favicon.png"


def show_help():
    print("Usage: python setup.py [option]\n")
    print("Options:")
    print("  --build   Install dependencies and build the executable")
    print("  --dev     Kill running app, build and launch")
    print("  --help    Show this message")


def install_deps():
    print("[*] Installing dependencies...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])


def build():
    print("[*] Building executable...")
    subprocess.run([
        sys.executable, "-m", "PyInstaller",
        "--onefile", "--noconsole",
        "--name", APP_NAME,
        "--add-data", f"{ICON};.",
        "--add-data", "locales;locales",
        "--collect-all", "winotify",
        ENTRY,
    ])
    print(f"[+] Executable created at dist\\{APP_NAME}.exe")


def kill_app():
    result = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {APP_NAME}.exe"],
        capture_output=True, text=True,
    )
    if APP_NAME in result.stdout:
        print(f"[*] Stopping {APP_NAME}.exe...")
        subprocess.run(["taskkill", "/F", "/IM", f"{APP_NAME}.exe"],
                        capture_output=True)


def clean_data():
    print("[*] Cleaning app data...")
    base = os.path.dirname(os.path.abspath(__file__))
    for name in [".config", ".history"]:
        path = os.path.join(base, name)
        if os.path.isfile(path):
            os.remove(path)
            print(f"    Removed {name}")
    images_dir = os.path.join(base, ".images")
    if os.path.isdir(images_dir):
        shutil.rmtree(images_dir)
        print("    Removed .images/")


def main():
    args = sys.argv[1:]

    if not args or "--help" in args or "-h" in args:
        show_help()
    elif "--build" in args:
        install_deps()
        build()
    elif "--dev" in args:
        kill_app()
        clean_data()
        install_deps()
        build()
        print(f"[*] Starting {ENTRY} in background...")
        subprocess.Popen(
            [sys.executable, ENTRY],
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
        )
        print(f"[+] {APP_NAME} started. You can close this terminal.")


if __name__ == "__main__":
    main()
