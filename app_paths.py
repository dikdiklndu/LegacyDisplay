"""Separate bundled resources from persistent user data for portable builds."""
import sys
from pathlib import Path

RESOURCE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else RESOURCE_DIR
