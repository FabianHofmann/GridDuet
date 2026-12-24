"""Find programs like the shell of the user does."""

import os
import shlex
import shutil
from collections.abc import Sequence


def runnable(command: Sequence[str]) -> list[str]:
    """Go through the login shell if the program is only on its path.

    An app that starts from the desktop does not get that path.
    """
    if shutil.which(command[0]) or "SHELL" not in os.environ:
        return list(command)
    return [os.environ["SHELL"], "-l", "-i", "-c", f"exec {shlex.join(command)}"]
