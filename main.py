"""Entry point for 远眺 · 护眼助手."""

import sys

from eyecare.app import run


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1:]))
