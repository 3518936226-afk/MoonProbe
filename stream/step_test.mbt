///|
fn partition_marker(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  let bad = !cuts.is_empty() && data.find(b"X") is Some(_)
  { code: if bad { "LOST" } else { "OK" }, value: "", events: [], }
}

///|
test "outstanding handoff can be consumed once and cannot alias a plan or reply" {
  let cuts = [2]
  let base = @stream.start_replay(b"abc", cuts)
  cuts.clear()
  guard base.poll() is Observe(_, policy, reply) else {
    fail("expected control")
  }
  let events = ["a"]
  policy.push(1)
  let second = reply({ code: "OK", value: "", events, })
  events.clear()
  let mut calls = 0
  let again = try {
    ignore(
      base.run((b, c) => {
        calls += 1
        partition_marker(b, c)
      }),
    )
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(again && calls == 0)
  let duplicate = try {
    ignore(reply(partition_marker(b"abc", [])))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(duplicate)
  let observed = []
  let outcome = second.run((_, c) => {
    observed.push(c.copy())
    c.clear()
    { code: "OK", value: "", events: ["a"], }
  })
  assert_true(observed == [[], [2], [2]])
  assert_true(outcome is None)
}

///|
test "interleaved searches can be suspended, reduced and verified independently" {
  let a = @stream.start_check(b"[0,\"X\",0]", json_mode=true, domain=b => {
    b.has_prefix(b"[")
  })
  let b = @stream.start_check(b"abc", limit=3)
  guard a.poll() is Observe(data, cuts, reply) else { fail("control") }
  let other = b.run(partition_marker)
  assert_true(other.status == "PASS" && other.exhaustive)
  let next = reply(partition_marker(data, cuts))
  let result = next.run(partition_marker)
  assert_true(result.status == "FAIL" && result.data == b"[\"X\"]")
  let raw = result.to_json().stringify()
  let verify = @stream.start_verify(raw).run(partition_marker)
  assert_true(verify.status == "FAIL")
  let ok = @stream.start_verify(raw).run((_, _) => partition_marker(b"", []))
  assert_true(ok.status == "PASS")
  let p = @stream.start_prefixes(b"abcX").run(partition_marker)
  assert_true(p.status == "FAIL")
}
