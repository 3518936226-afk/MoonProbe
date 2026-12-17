"""Embed five trusted MoonBit JS executables as classic inline script text."""
from hashlib import sha256
import json
from pathlib import Path
import re


def render(capsule: Path) -> str:
    """Return the script body only. Keep the capsule's LICENSES with the page."""
    files = json.loads((capsule / "manifest.json").read_bytes())["files"]
    parts = ['''(() => {
"use strict";
function execute(program, witness) {
  const env = Object.create(null);
  if (witness !== undefined) env.MOONPROBE_REFERENCE_WITNESS = witness;
  let line;
  program({
    log(value) {
      if (typeof value !== "string" || line !== undefined)
        throw new Error("Expected one MoonBit JSON report");
      line = value;
    }
  }, {env});
  if (line === undefined) throw new Error("Missing MoonBit JSON report");
  return JSON.parse(line);
}
''']
    # Scope every executable independently. Keep the compiler output verbatim,
    # including its entry point. No run-time source transformation is needed.
    for name, symbol in (
        ("original", "previewBefore"),
        ("candidate", "previewAfter"),
        ("repair-before", "repairBefore"),
        ("repair-fixed", "repairFixed"),
        ("repair-current", "repairCurrent"),
    ):
        rel = f"compiled/{name}.cjs"
        data = (capsule / rel).read_bytes()
        if sha256(data).hexdigest() != files.get(rel):
            raise ValueError(f"Manifest mismatch for {rel}")
        source = data.decode("utf-8")
        if re.search(r"\b(?:eval|Function|require|import|fetch|WebSocket|XMLHttpRequest)\s*\(", source):
            raise ValueError(f"Unexpected host dependency in {rel}")
        parts.extend((f"// {rel}\nfunction {symbol}(console, process) {{\n", source, "\n}\n"))
    parts.append('''
globalThis.runPreview = function runPreview() {
  return {before: execute(previewBefore), after: execute(previewAfter)};
};
globalThis.runRepair = function runRepair() {
  const before = execute(repairBefore);
  const record = before.comparison;
  if (record?.format !== 2 || record.status !== "FAIL")
    throw new Error("Expected a format 2 reference failure");
  const raw = JSON.stringify(record);
  return {before, fixed: execute(repairFixed, raw), current: execute(repairCurrent, raw)};
};
})();
''')
    result = "".join(parts)
    # HTML tokenization runs before JavaScript parsing, including in strings.
    if re.search(r"</?script\b|<!--|\x00", result, re.I):
        raise ValueError("Unsafe inline script delimiter in compiler output")
    return result
