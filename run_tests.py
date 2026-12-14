"""Run the publication suite without downloading third-party benchmark data."""
import argparse
import importlib
import json
import os
import platform
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from build_native import ROOT, artifact_paths

GROUPS = (
    ("test_context_codecs", "ContextTests", ()),
    ("test_grammar_context", "GrammarArchiveTests", ()),
    ("test_native_context", "NativeTests", ("test_exact_frozen_corpus",)),
    ("test_prose_study", "ProtocolTests", ()),
    ("test_prose_study", "NativeV1Tests",
     ("test_exact_frozen_corpus", "test_standalone_binary_and_no_overwrite")),
    ("test_framed", "FramedTests", ("test_multi_megabyte_and_max_chunk",)),
    ("test_scaling", "ScalingTests",
     ("test_legacy_block_identity", "test_stream_payload_matches_monolithic_blocks",
      "test_large_frames_and_worker_identity")),
    ("test_distribution", "DistributionTests", ()),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.report and args.report.exists():
        raise FileExistsError(args.report)
    paths = artifact_paths()
    for path in paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"Run build_native.py first: {path.name}")
    environment = {
        "CTX_LIBRARY": paths["context_native"],
        "CTX1_LIBRARY": paths["context_v1"],
        "CTX_FRAMED_EXE": paths["ctx1f"],
        "SCALE_FRAME_EXE": paths["ctx1-scale"],
        "SCALE_STREAM_EXE": paths["ctx1-stream"],
        "SCALE_LIBRARY": paths["scaling-core"],
    }
    os.environ.update({key: str(value) for key, value in environment.items()})
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    suite = unittest.TestSuite()
    selected, excluded = [], []
    loader = unittest.TestLoader()
    for module_name, class_name, omissions in GROUPS:
        cls = getattr(importlib.import_module(module_name), class_name)
        for method in loader.getTestCaseNames(cls):
            name = f"{module_name}.{class_name}.{method}"
            if method in omissions:
                excluded.append(name)
            else:
                selected.append(name)
                suite.addTest(cls(method))
    start = time.perf_counter()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(), "python": platform.python_version(),
        "purpose": "Publication correctness, not a new compression benchmark.",
        "tests_run": result.testsRun, "successful": result.wasSuccessful(),
        "seconds": time.perf_counter() - start, "selected_tests": selected,
        "excluded_historical_tests": excluded,
        "exclusion_reason": "External corpus/golden files or original executable "
                            "layout required; synthetic/sample equivalents added separately.",
        "failures": [str(test) for test, _ in result.failures],
        "errors": [str(test) for test, _ in result.errors],
        "skipped": [(str(test), reason) for test, reason in result.skipped],
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"historical_tests_not_selected={len(excluded)}", flush=True)
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
