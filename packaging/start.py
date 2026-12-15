import multiprocessing
import os
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.stdout is None:  # the windowed program has no console; some libraries print anyway
        sys.stdout = sys.stderr = open(os.devnull, "w")  # noqa: SIM115
    from boardlift.cli import main

    raise SystemExit(main())
