"""One package per feature. Features may use the core, but not each other."""

from importlib import import_module
from pkgutil import walk_packages


def load_features() -> None:
    """Import every feature, so that its actions and run steps register."""
    for module in walk_packages(__path__, f"{__name__}."):
        import_module(module.name)
