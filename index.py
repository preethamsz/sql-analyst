"""Vercel starts the web app from this file. On your own computer, use: python src/app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import app as web  # noqa: E402

web.address_header = "x-real-ip"      # Vercel writes each visitor's address here, so nobody can fake it
app = web.app
