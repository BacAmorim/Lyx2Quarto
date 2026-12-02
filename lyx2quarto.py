#!/usr/bin/env python3
"""Executable entrypoint for Lyx2Quarto."""

from __future__ import annotations

import sys

from lyx2quarto.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
