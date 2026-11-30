"""Harness adapter contract: one adapter per agent harness, official ones delegate to `gbrain setup`"""
from __future__ import annotations


class HarnessAdapter:
    """name: --harness value; aliases: other names GBrain may use for it.
    Official adapters are wired by `gbrain setup`; bridge adapters implement status, wire and remove."""
    name = ""
    label = ""
    aliases: tuple[str, ...] = ()
    official = False

    def official_names(self) -> tuple[str, ...]:
        """Names to ask `gbrain setup` about, most specific first"""
        return (self.name, *self.aliases)

    def status(self, args) -> dict:
        raise NotImplementedError

    def wire(self, args) -> dict:
        raise NotImplementedError

    def remove(self, args) -> dict:
        raise NotImplementedError


class OfficialHarness(HarnessAdapter):
    """Wired entirely by GBrain; projectops only previews and runs `gbrain setup`"""
    official = True

    def __init__(self, name: str, label: str):
        self.name = name
        self.label = label
