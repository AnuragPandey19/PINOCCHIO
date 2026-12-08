"""Honest evaluation on labelled patches (v3). Owner: Anurag.

    normalise.py  removes tool fingerprints that leak the label (see its docstring)
    dataset.py    loads Multi_Benchmarks.zip, normalises, draws a reproducible sample
    runner.py     runs the model jury on each patch, appends one JSON line per patch
    metrics.py    accuracy, false-accept rate, coverage, AUC - with confidence intervals
"""
