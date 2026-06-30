from __future__ import annotations

import tkinter as tk
from pathlib import Path

if __package__ in {None, ""}:


    import sys
    from importlib import import_module

    package_dir = Path(__file__).resolve().parent
    sys.path.insert(0, str(package_dir.parent))
    package_name = package_dir.name

    GameController = import_module(f"{package_name}.controllers").GameController
    MissionModel = import_module(f"{package_name}.models").MissionModel
    GameView = import_module(f"{package_name}.views").GameView
else:
    from .controllers import GameController
    from .models import MissionModel
    from .views import GameView


def main() -> None:
    root = tk.Tk()
    assets_dir = Path(__file__).resolve().parent / "assets"
    model = MissionModel()
    view = GameView(root, assets_dir)
    GameController(model, view)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()
