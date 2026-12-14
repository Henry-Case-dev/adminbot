#!/usr/bin/env python3
"""Executor launcher: load the deployed product .env inside this process.

No secret is printed.  The candidate runner tree is read-only for the run.
"""
import runpy
import sys

from dotenv import load_dotenv

load_dotenv("/var/www/admin_bot/.env", override=False)
script = sys.argv[1]
sys.argv = [script, *sys.argv[2:]]
runpy.run_path(script, run_name="__main__")
