# Reproduce an incomplete UTF-8 read

From the module root run `moon run examples/stream --target wasm-gc`. The example decodes each block too early and prints a FAIL record with a cut at byte 7. It then uses `verify_witness` to check both original and reduced plans against a corrected decoder. The expected process exit code is zero.

[Example source](https://github.com/3518936226-afk/MoonProbe/blob/main/examples/stream/main.mbt) · [Stream tests](https://mooncakes.io/docs/3518936226-afk/moonprobe@0.5.0/stream)
