"""Starts the service for the app, or runs "breview init"."""
import os, sys

from api import server
from config import init

if __name__ == "__main__":
    os.umask(0o077)
    init.main(*sys.argv[2:]) if sys.argv[1] == "init" else server.main()
