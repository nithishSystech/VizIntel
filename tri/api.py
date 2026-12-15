"""Standalone VizIntel API entry point. No Node or frontend build required."""
import sys
from .web import main

if __name__ == '__main__':
    main(['--api-only', '--port', '8004', *sys.argv[1:]])
