"""python -m fuck_data_brokers"""
import sys

from .cli import main

sys.exit(main() or 0)
