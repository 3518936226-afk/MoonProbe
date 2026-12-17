///|
test "witness replay compares controls across different cuts of the same bytes" {
  let bug = fn(_ : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    {
      code: if cuts.is_empty() {
        "OK"
      } else {
        "LOST"
      },
      value: "",
      events: [],
    }
  }
  let r = @stream.check(b"abc", bug)
  @debug.assert_eq(r.original == r.data, true)
  @debug.assert_eq(r.original_cuts == r.cuts, false)
  let mut calls = 0
  let unstable = try {
    ignore(
      @stream.verify_witness(r.to_json().stringify(), (_, _) => {
        calls += 1
        // Each replay agrees internally, but the unsplit observations disagree.
        { code: "OK", value: if calls <= 4 { "a" } else { "b" }, events: [], }
      }),
    )
    false
  } catch {
    @stream.Unstable => true
    _ => false
  }
  @debug.assert_eq(unstable, true)
}

///|
test "a stable signature cannot hide a changed observation on final replay" {
  for drift_control in [false, true] {
    let mut count = 0
    let r = @stream.check(b"abc", (_, cuts) => {
      let control = cuts.is_empty()
      if (drift_control && control) || (!drift_control && cuts.length() == 1) {
        count += 1
      }
      // The control has been seen three times, the accepted single cut once.
      let changed = if drift_control {
        control && count > 3
      } else {
        cuts.length() == 1 && count > 1
      }
      {
        code: if control {
          "OK"
        } else {
          "LOST"
        },
        value: if changed {
          "new"
        } else {
          "old"
        },
        events: [],
      }
    })
    @debug.assert_eq(r.status, "UNSTABLE")
    @debug.assert_eq(r.difference is None, true)
  }
}

///|
test "values and events may differ across distinct schedules or payloads" {
  let mut calls = 0
  let observe = fn(b : Bytes, c : Array[Int32]) -> @stream.Observation {
    calls += 1
    {
      code: if c.is_empty() {
        "OK"
      } else {
        "LOST"
      },
      value: b.length().to_string(),
      events: [c.length().to_string()],
    }
  }
  let cuts_only = @stream.check(b"abc", observe)
  @debug.assert_eq(cuts_only.status, "FAIL")
  @debug.assert_eq(calls, 11)
  calls = 0
  let same = @stream.verify_witness(cuts_only.to_json().stringify(), observe)
  @debug.assert_eq(same.status, "FAIL")
  @debug.assert_eq(calls, 8)
  let shorter = @stream.check(b"abc", observe, domain=_ => true)
  @debug.assert_eq(shorter.status, "FAIL")
  @debug.assert_eq(shorter.data.length(), 2)
  calls = 0
  let both = @stream.verify_witness(shorter.to_json().stringify(), observe)
  @debug.assert_eq(both.status, "FAIL")
  @debug.assert_eq(calls, 8)
  let identical = @stream.check(b"ab", observe)
  calls = 0
  ignore(@stream.verify_witness(identical.to_json().stringify(), observe))
  @debug.assert_eq(calls, 4)
}
