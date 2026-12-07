#!/usr/bin/env python3

"""
Termux Setup Script (fixed 2026-12-07)

Installs X11 dependencies, Python libraries, downloads Chromium v146 aarch64,
installs the .deb package, and marks the package on hold to prevent updates.

Fixes vs the original in AbdulQayoomBoohar/termuxchromium:
1. BUG - Step 3 killed the whole install: `pkg install -y xvfb xorg-server-xvfb`
   fails because there is NO package called `xvfb` in Termux
   (`pkg show xvfb` -> "E: No packages found", `apt-cache search xvfb`
   only finds `xorg-server-xvfb` and `python-xvfbwrapper`).
   The script exited there, so Chromium was never downloaded or installed.
   Fixed: install only `xorg-server-xvfb`.
2. BUG - Step 5 could kill the install too: `pip install flask pyppeteer requests`
   ran with check=True, so if pyppeteer failed (old package, Python 3.14
   on aarch64) the script exited before Chromium. Fixed: install flask and
   requests first, try pyppeteer separately and only warn if it fails.
3. Download had no check: a partial .deb was kept and install was attempted.
   Fixed: re-download if the file is missing or smaller than 100 MB.
4. Lock ran even if the install had failed, and was never verified.
   Fixed: only hold after `chromium --version` proves v146 is installed,
   then verify with `apt-mark showhold`.
"""

import os
import sys
import subprocess
import urllib.request

CHROMIUM_URL = "https://github.com/AbdulQayoomBoohar/termuxchromium/releases/download/v146.0.7680.177/chromium_146.0.7680.177-1_aarch64.deb"
DEB_FILENAME = "chromium_146.0.7680.177-1_aarch64.deb"
EXPECTED_VERSION = "146.0.7680.177"
MIN_DEB_BYTES = 100 * 1024 * 1024


def run(cmd, check=True):
    print(f"\n[+] Running: {cmd}")
    res = subprocess.run(cmd, shell=True)
    if check and res.returncode != 0:
        print(f"[-] Command failed with exit code {res.returncode}: {cmd}")
        sys.exit(res.returncode)
    return res.returncode


def download_file(url, output_path):
    print(f"\n[+] Downloading {url} -> {output_path}...")

    def reporthook(blocknum, blocksize, totalsize):
        read = blocknum * blocksize
        if totalsize > 0:
            percent = min(100.0, read * 100.0 / totalsize)
            mb_read = read / (1024 * 1024)
            mb_total = totalsize / (1024 * 1024)
            print(f"\r    Progress: {percent:.1f}% ({mb_read:.1f}/{mb_total:.1f} MB)", end="", flush=True)

    urllib.request.urlretrieve(url, output_path, reporthook=reporthook)
    print("\n[+] Download finished.")


def main():
    print("========================================")
    print("       Termux Chromium Environment Setup ")
    print("========================================")

    # 1. Update pkg repositories
    print("\n--- Step 1: Updating package repository ---")
    run("pkg update -y")

    # 2. Install x11-repo
    print("\n--- Step 2: Installing x11-repo ---")
    run("pkg install -y x11-repo")

    # 3. Install Xvfb
    # FIX: `xvfb` is not a Termux package. Only `xorg-server-xvfb` exists
    # and provides the Xvfb server. Installing `xvfb` made apt fail here
    # and the old script exited before ever reaching Chromium.
    print("\n--- Step 3: Installing xorg-server-xvfb ---")
    run("pkg install -y xorg-server-xvfb")

    # 4. Install python (if not already installed)
    print("\n--- Step 4: Ensuring python & dependencies ---")
    run("pkg install -y python")

    # 5. Install Python libraries
    # FIX: pyppeteer must not kill the Chromium install. Install the
    # libraries that work first, then try pyppeteer on its own and
    # only warn if it fails on this Python / aarch64.
    print("\n--- Step 5: Installing Python libraries (flask, requests, pyppeteer) ---")
    run("pip install --upgrade pip", check=False)
    run("pip install flask requests", check=False)
    if run("pip install pyppeteer", check=False) != 0:
        print("[!] WARNING: pyppeteer failed to install, continuing anyway.")
        print("[!] Chromium install below is not affected by this.")

    # 6. Download Chromium deb package
    print("\n--- Step 6: Downloading Chromium package ---")
    need_download = True
    if os.path.exists(DEB_FILENAME):
        size = os.path.getsize(DEB_FILENAME)
        if size >= MIN_DEB_BYTES:
            print(f"[!] {DEB_FILENAME} already exists ({size // (1024 * 1024)} MB), skipping download.")
            need_download = False
        else:
            print(f"[!] {DEB_FILENAME} exists but is only {size} bytes (partial), re-downloading.")
            os.remove(DEB_FILENAME)
    if need_download:
        download_file(CHROMIUM_URL, DEB_FILENAME)
        size = os.path.getsize(DEB_FILENAME)
        if size < MIN_DEB_BYTES:
            print(f"[-] Download looks incomplete: {size} bytes, expected over 100 MB.")
            sys.exit(1)

    # 7. Install Chromium .deb
    print("\n--- Step 7: Installing Chromium .deb package ---")
    ret = run(f"apt install -y ./{DEB_FILENAME}", check=False)
    if ret != 0:
        print("[!] Trying dpkg -i fallback with apt-get fix-broken...")
        run(f"dpkg -i ./{DEB_FILENAME}", check=False)
        run("apt-get install -f -y")

    # Verify the install before claiming success or locking anything.
    print("\n--- Step 7b: Verifying Chromium install ---")
    ver = subprocess.run("chromium --version", shell=True, capture_output=True, text=True)
    print(ver.stdout.strip() or ver.stderr.strip())
    if ver.returncode != 0 or EXPECTED_VERSION not in ver.stdout:
        print(f"[-] Chromium {EXPECTED_VERSION} is not working after install, not locking.")
        sys.exit(1)
    print(f"[+] Chromium {EXPECTED_VERSION} verified.")

    # 8. Lock Chromium version
    # Only reached after a verified install. Package name is `chromium`
    # (checked in the .deb control file: Package: chromium, 146.0.7680.177-1).
    print("\n--- Step 8: Locking Chromium version to prevent updates ---")
    run("apt-mark hold chromium")
    held = subprocess.run("apt-mark showhold", shell=True, capture_output=True, text=True)
    print(held.stdout.strip())
    if "chromium" not in held.stdout:
        print("[-] apt-mark hold did not stick, Chromium is not locked.")
        sys.exit(1)
    print("[+] Chromium is on hold, updates will not replace it.")

    print("\n========================================")
    print("   Setup Complete! Chromium is locked!  ")
    print("========================================")


if __name__ == "__main__":
    main()
