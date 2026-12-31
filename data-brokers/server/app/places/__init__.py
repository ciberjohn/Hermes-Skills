"""Plug-in places. Upstream places work without anything here.

To add one (for example Portugal, pt-PT), drop a module in this folder, say pt.py, that defines:

    PLACE = {
        "id": "portugal",                    # must not be an upstream id
        "label": "Portugal",
        "deadline_days": 30,
        "market": "PT",                      # country code for documented coverage
        "covers": lambda key, broker: ...,   # -> bool: may this broker be written to from here?
        "letter": lambda profile, broker, ref: (subject, body),
    }

It then appears in the dashboard's "Where you live" list. Nothing else changes: the letter goes through the same
propose, approve and send gate.
"""
import importlib
import pkgutil


def load() -> dict:
    found = {}
    for module in pkgutil.iter_modules(__path__):
        place = getattr(importlib.import_module(__name__ + "." + module.name), "PLACE", None)
        if place:
            found[place["id"]] = place
    return found


PLUGINS = load()
