#!/usr/bin/env python3
"""Check (or regenerate) the example PDFs built by scripts/example_pdfs/*.py.

Every generator module exposes ``OUTPUT`` (path relative to the repository
root) and ``build()`` returning the PDF bytes. Without arguments the script
fails if a committed PDF differs from what its generator produces; with
``--write`` it rewrites the files.
"""
import importlib
import pathlib
import pkgutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def generators():
    package = importlib.import_module("scripts.example_pdfs")
    for info in pkgutil.iter_modules(package.__path__):
        if info.name.startswith("_") or info.name == "writer":
            continue
        module = importlib.import_module("scripts.example_pdfs." + info.name)
        if hasattr(module, "build") and hasattr(module, "OUTPUT"):
            yield info.name, module


def main():
    write = "--write" in sys.argv[1:]
    failed = False
    for name, module in generators():
        data = module.build()
        if data != module.build():
            print("{}: build() is not deterministic".format(name))
            failed = True
            continue
        target = ROOT / module.OUTPUT
        if write:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            print("wrote {} ({} bytes)".format(module.OUTPUT, len(data)))
        elif not target.exists() or target.read_bytes() != data:
            print("{}: {} is missing or out of date; run with --write".format(
                name, module.OUTPUT))
            failed = True
        else:
            print("ok: {}".format(module.OUTPUT))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
