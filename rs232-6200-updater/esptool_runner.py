"""Frozen console entry point for esptool, bundled beside the GUI updater."""

import runpy

runpy.run_module("esptool", run_name="__main__")
