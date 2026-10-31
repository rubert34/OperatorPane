"""Migrated operators. Importing this package registers them."""

from ..registry import REGISTRY
from .part_box import PartBoxAdapter
from .partdesign_extrude import PadAdapter, PocketAdapter
from .partdesign_fillet import FilletAdapter
from .partdesign_revolution import RevolutionAdapter

for _adapter in (PartBoxAdapter, PadAdapter, PocketAdapter, RevolutionAdapter, FilletAdapter):
    REGISTRY.register(_adapter)
