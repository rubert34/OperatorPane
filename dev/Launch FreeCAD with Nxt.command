#!/bin/bash
# Double-click: open the isolated FreeCAD with the Nxt add-on, GenSurf and a small try-out model.
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$HERE/launch.sh" --nxt --open "$HERE/external/Nxt try-out.FCStd"
