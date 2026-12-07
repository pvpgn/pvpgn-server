#!/usr/bin/env python3
"""Run every protocol test file against one installed tree.

Usage:
    python3 run_all.py --install-root <directory the servers were installed into>

Each file starts its own private servers, so they run one after another.
"""

import argparse
import os
import subprocess
import sys

TEST_FILES = ("test_protocol.py", "test_realm.py", "test_wol.py")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install-root", required=True, help="directory the servers were installed into")
    options = parser.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    failed = []
    for name in TEST_FILES:
        print("=== %s" % name, flush=True)
        code = subprocess.call([sys.executable, os.path.join(here, name), "--install-root", options.install_root])
        if code != 0:
            failed.append(name)
    if failed:
        print("FAILED: %s" % ", ".join(failed), flush=True)
        return 1
    print("all protocol test files passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
