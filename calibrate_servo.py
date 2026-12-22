#!/usr/bin/env python3
"""Compatibility entry point for installed Jetson desktop shortcuts."""
from pathlib import Path
import runpy
import sys


if __name__ == '__main__':
    source = Path(__file__).resolve().parent / 'src'
    sys.path.insert(0, str(source))
    runpy.run_path(str(source / 'calibrate_servo.py'), run_name='__main__')
