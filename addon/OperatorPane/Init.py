# Operator Pane addon - application-side init.
# The addon is GUI-only; nothing is registered without the GUI.

import os
import sys

# FreeCAD's embedded Python ignores PYTHONPYCACHEPREFIX. Honour it here, so that the dev
# launcher (which sets it) keeps bytecode caches out of the project tree.
if os.environ.get("PYTHONPYCACHEPREFIX") and not sys.pycache_prefix:
    sys.pycache_prefix = os.environ["PYTHONPYCACHEPREFIX"]
