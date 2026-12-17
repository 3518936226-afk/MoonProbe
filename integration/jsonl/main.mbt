///|
priv struct Example {
  name : String
  data : Bytes
  code : String
  values : Array[String]
  fault : Int32?
}

///|
fn ex(
  name : String,
  raw : String,
  code : String,
  values : Array[String],
  fault? : Int32,
) -> Example {
  { name, data: @utf8.encode(raw), code, values, fault, }
}

///|
fn check_reads(
  s : Example,
  cuts : Array[Int32],
  reads : Array[Int32],
  activity : Activity,
) -> Unit raise {
  let mut at = 0
  let mut next = 0
  let mut done = false
  for n in reads {
    if n > 0 {
      assert_false(done)
      at += n
      let edge = cuts.get(next).unwrap_or(s.data.length())
      assert_true(at <= edge)
      if at == edge && next < cuts.length() {
        next += 1
        activity.boundaries += 1
      }
    } else if n == 0 {
      assert_true(at == s.data.length())
      done = true
    } else {
      assert_true(n == -1 && Some(at) == s.fault)
      done = true
    }
  }
  if s.code == "OK" {
    assert_true(done && reads.last() == Some(0) && next == cuts.length())
  }
  if s.code == "READ" {
    assert_true(done && reads.last() == Some(-1))
  }
}

///|
async fn examples() -> Json {
  let long = String::make(1300, 'x')
  let samples = [
    ex("empty", "", "OK", []),
    ex("blank", "\n\r\n \t\n", "OK", []),
    ex("bom", "\uFEFF1\n", "JSON", []),
    ex("second-bom", "1\n\uFEFF2\n", "JSON", ["1"]),
    ex("in-text", "\"\uFEFF\"\n", "OK", ["\"\uFEFF\""]),
    ex("crlf", "1\r\n  \t\r\nnull\nfalse\r\n", "OK", ["1", "null", "false"]),
    ex("cr-only", "1\r2\n", "JSON", []),
    ex("unicode", "\"广州🌅\"\n{\"雪\":1}", "OK", [
      "\"广州🌅\"", "{\"雪\":1}",
    ]),
    ex("escaped", "\"a\\nb\"\n[true,false]\n", "OK", [
      "\"a\\nb\"", "[true,false]",
    ]),
    ex("no-newline", "42", "OK", ["42"]),
    ex("bad-line", "1\n!\n2\n", "JSON", ["1"]),
    ex("unfinished", "1\n{\"x\":", "JSON", ["1"]),
    {
      name: "bad-utf8",
      data: b"1\n\"\xff\"\n2\n",
      code: "UTF8",
      values: ["1"],
      fault: None,
    },
    {
      name: "partial-utf8",
      data: b"1\n\"\xf0\x9f",
      code: "UTF8",
      values: ["1"],
      fault: None,
    },
    ex("read-first", "1\n2\n", "READ", [], fault=0),
    ex("read-between", "1\n2\n", "READ", ["1"], fault=2),
    ex("read-partial", "1\n[2,3]\n", "READ", ["1"], fault=4),
    ex("read-no-eof", "1\n2", "READ", ["1"], fault=3),
    ex("large", "\"" + long + "\"\r\n1\n", "OK", ["\"" + long + "\"", "1"]),
  ]
  let activity = Activity::new()
  let mut checked = 0
  let mut fault_plans = 0
  for s in samples {
    let fail_at = s.fault
    let n = s.data.length()
    let observer = async fn(
      data : Bytes,
      cuts : Array[Int32],
    ) -> @stream.Observation {
      let reads = []
      let result = exercise(data, cuts, reads~, activity~, fail_at?)
      check_reads(s, cuts, reads, activity)
      guard result.code == s.code && result.events == s.values else {
        fail(
          "unexpected JSONL result for \{s.name}: \{result.code} \{result.value}",
        )
      }
      if cuts.is_empty() {
        match s.name {
          "large" => assert_true(reads == [1024, 282, 0])
          "no-newline" => assert_true(reads == [2, 0, 0])
          "bad-line" => assert_true(reads == [6])
          _ => ()
        }
      }
      if s.name == "large" && cuts == [1025] {
        assert_true(reads == [1024, 1, 281, 0])
      }
      if s.name == "bad-line" && cuts.length() == n - 1 {
        assert_true(reads == [1, 1, 1, 1])
      }
      result
    }
    // Capture a stable control, including the empty reader. Only nonempty
    // schedules contribute to checked. Avoid counting n=2 twice.
    assert_true(@stream.start_replay(s.data, []).run_async(observer) is None)
    let singles = if n > 128 {
      [1, 1023, 1024, 1025, n - 1]
    } else {
      Array::makei((n - 1).max(0), i => i + 1)
    }
    let plans = singles.map(i => [i])
    if n > 2 {
      plans.push(Array::makei(n - 1, i => i + 1))
    }
    for cuts in plans {
      assert_true(
        @stream.start_replay(s.data, cuts).run_async(observer) is None,
      )
    }
    if s.fault is Some(_) {
      fault_plans += plans.length()
    }
    checked += plans.length()
  }
  assert_true(activity.observations == 2 * samples.length() + 4 * checked)
  assert_true(
    activity.pauses == activity.positive + activity.eof + activity.errors,
  )
  {
    "cases": samples.length(),
    "checked": checked,
    "readErrorCases": samples.filter(s => s.fault is Some(_)).length(),
    "readErrorPlans": fault_plans,
    "observations": activity.observations,
    "pauses": activity.pauses,
    "dataReads": activity.positive,
    "eofReads": activity.eof,
    "readErrors": activity.errors,
    "boundaries": activity.boundaries,
    "capacitySplits": activity.capacity_splits,
  }
}

///|
async fn main {
  let json : Json = {
    "status": "PASS",
    "jsonl": examples(),
    "injected": injection(),
  }
  println(json.stringify())
}
