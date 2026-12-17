///|
/// This synthetic log allows lowercase ASCII and LF. Ignore empty records.
fn allowed(data : Bytes) -> Bool {
  data.length() > 0 &&
  data.iter().all(c => c == b'\n' || (c >= b'a' && c <= b'z'))
}

///|
fn rows(n : Int32) -> @stream.Observation {
  { code: "OK", value: n.to_string(), events: [], }
}

///|
/// Count each nonempty line, including one without a final LF.
fn expected(data : Bytes) -> @stream.Observation {
  rows(@utf8.decode_lossy(data).split("\n").count_if(s => !s.is_empty()))
}

///|
/// The regression counts a record only when it sees LF. The fix flushes at EOF.
fn read(data : Bytes, cuts : Array[Int32], flush : Bool) -> @stream.Observation {
  let chunks = @stream.chunks(data, cuts) catch { _ => abort("bad plan") }
  let mut n = 0
  let mut pending = false
  for chunk in chunks {
    for c in chunk {
      if c == b'\n' && pending {
        n += 1
      }
      pending = c != b'\n'
    }
  }
  if flush && pending {
    n += 1
  }
  rows(n)
}

///|
fn main {
  let data = b"ok\nend"
  let broken = fn(data, cuts) { read(data, cuts, false) }
  let check = @stream.check(data, broken)
  assert_true(check.exhaustive && check.status == "PASS")
  let spec = @stream.Reference::new("log-rows/v1", expected, domain=allowed)
  let issue = spec.compare(data, broken, cuts=[3])
  assert_true(
    issue.status == "FAIL" &&
    issue.minimal &&
    issue.cuts.is_empty() &&
    issue.data.length() == 3,
  )
  let saved = issue.to_json().stringify()
  let old = spec.verify(saved, broken)
  let fixed = spec.verify(saved, (data, cuts) => read(data, cuts, true))
  assert_true(
    old.status == "FAIL" &&
    old.original == issue.difference &&
    old.reduced == issue.difference,
  )
  assert_true(
    fixed.status == "PASS" && fixed.original is None && fixed.reduced is None,
  )
  println("Partitions \{check.status} (\{check.checked} splits)")
  let diff = old.expected
  println(
    "Reference \{issue.status} (expected \{diff.expected_item.unwrap()}, got \{diff.actual_item.unwrap()})",
  )
  let short = @utf8.decode_lossy(issue.data).replace_all(old="\n", new="\\n")
  println("Reduced to \"\{short}\" with \{issue.cuts.length()} cuts")
  println("Replay \{old.status} before, \{fixed.status} after")
}
