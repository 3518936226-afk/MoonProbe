# Independently testing the preview proposal

The [stand-alone test](previews_test.mbt) uses only the public API of the pinned MoonStream checkout. See [the reproduction steps](README.md). The optional two-file diff is generated from an isolated experiment. It is not a released fix. A maintainer can use the test alone and decide whether the prefix policy is desirable.

To create the independent archive in a new directory, follow the cache and baseline instructions in [the verification guide](../../../docs/VERIFICATION.md), then run from the MoonProbe root.

~~~sh
python -B scripts/package-review.py --candidate work/preview-fix --out work/review-new
~~~

The archive contains the test, optional diff, a short guide, the original Apache license and a local verification summary. The packager extracts the pinned core again and uses the system Git program to check and apply the generated diff. The applied files must match the exact hashes of the candidate that was measured. The original upstream checkout is never edited. Read the [event delivery costs](../../../docs/BENCHMARK.md) before evaluating the change in a user interface.

