#!/usr/bin/env python3
"""Temporary executor launcher: load product env inside the process, run script.

No secret is printed. The env file is only loaded into this process; the
candidate files are not modified.
"""
import runpy
import sys

from dotenv import load_dotenv

load_dotenv("/var/www/admin_bot/.env", override=False)
script = sys.argv[1]
sys.argv = [script, *sys.argv[2:]]
runpy.run_path(script, run_name="__main__")
