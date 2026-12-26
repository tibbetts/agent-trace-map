#!/usr/bin/env python3
"""Draw your coding agents and the kinds of tool call they make. Needs Python 3.9 or later, nothing else."""
import sys

if sys.version_info < (3, 9):
    sys.exit('trace-map needs Python 3.9 or later.')

if __name__ == '__main__':
    from tracemap.cli import main
    sys.exit(main())
