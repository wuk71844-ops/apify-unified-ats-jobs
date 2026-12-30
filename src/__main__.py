"""Module entrypoint (`python -m src`)."""

import asyncio
import sys

from .main import Actor, _run_local_cli, main

if __name__ == "__main__":
    if "--local-input" in sys.argv or Actor is None:
        _run_local_cli()
    else:
        asyncio.run(main())
