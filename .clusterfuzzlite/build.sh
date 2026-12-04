#!/bin/bash -eu
# Build the pdfreader fuzz targets for ClusterFuzzLite.

# pdfreader is pure Python; install it together with its runtime dependencies.
pip3 install .

# Seed corpora (built from the generated sample PDFs) and the PDF dictionary.
python3 fuzz/make_seeds.py "$OUT"

for fuzzer in fuzz/fuzz_*.py; do
  name=$(basename -s .py "$fuzzer")
  # --collect-all bundles the CMap data files that pdfreader loads at runtime.
  compile_python_fuzzer "$fuzzer" --collect-all pdfreader
  cp fuzz/pdf.dict "$OUT/$name.dict"
  # A hang is reported after 30 s (far above any legitimate parse of the
  # bounded inputs), and inputs are capped to keep each run fast.
  printf '[libfuzzer]\nmax_len=262144\ntimeout=30\n' > "$OUT/$name.options"
done
