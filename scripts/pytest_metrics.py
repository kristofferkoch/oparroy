"""Emit pytest stage metrics only for a complete JUnit report."""
# ruff: noqa: INP001 - standalone CI script

import sys
import xml.etree.ElementTree as ET

try:
    root = ET.parse(sys.argv[1]).getroot()  # noqa: S314 - local pytest output
except OSError, ET.ParseError:
    sys.exit(1)
suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
if not suites:
    sys.exit(1)
try:
    totals = [
        (key, sum(int(s.attrib.get(key, "0")) for s in suites))
        for key in ("tests", "failures", "errors", "skipped")
    ]
except ValueError:
    sys.exit(1)
for key, value in totals:
    sys.stdout.write(f"pytest_{key} {value}\n")
