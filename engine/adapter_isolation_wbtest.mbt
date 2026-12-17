///|
fn invoice_spec() -> Spec raise ProbeError {
  load_spec({
    "name": "invoice",
    "adapter_id": "billing",
    "input_schema": {
      "type": "object",
      "properties": {
        "rows": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": { "paid": { "type": "boolean" } },
            "required": ["paid"],
          },
          "maxItems": 1,
          "minItems": 1,
        },
      },
      "required": ["rows"],
    },
  })
}

///|
test "callbacks can edit nested values without altering cases or generated evidence" {
  let spec = invoice_spec()
  let c = generate(spec, 17, 1)[0]
  let saved = canonical(c.args)
  let remove : Adapter = {
    family: spec.adapter,
    version: "1",
    invoke: args => {
      obj(arr(field(args, "rows"))[0]).remove("paid")
      Err("DEBIT")
    },
  }
  let outcome = run_adapter(spec, c, remove)
  assert_true(outcome.called && canonical(c.args) == saved)
  let report = test_adapter_report(spec, 17, 1, remove)
  let corpus = arr(field(report, "corpus"))
  for name in ["original_input", "reduced_input"] {
    assert_true(canonical(field(corpus[0], name)) == saved)
  }
  let again = replay_adapter_report(spec, corpus, remove)
  assert_true(num(field(again, "failed")) == 1.0)
}

///|
test "replaying a serialized corpus twice keeps equal inputs equal" {
  let spec = invoice_spec()
  let source : Adapter = {
    family: spec.adapter,
    version: "1",
    invoke: _ => Err("DEBIT"),
  }
  let wire = field(test_adapter_report(spec, 17, 1, source), "corpus").stringify()
  let parsed = parse_bounded_json(wire)
  let corpus = arr(parsed)
  let mut calls = 0
  let fix : Adapter = {
    family: spec.adapter,
    version: "2",
    invoke: args => {
      calls += 1
      arr(field(args, "rows")).clear()
      Ok(args)
    },
  }
  for n in [1, 2] {
    let replay = replay_adapter_report(spec, corpus, fix)
    assert_true(num(field(replay, "passed")) == 1.0)
    assert_true(calls == n && parsed.stringify() == wire)
  }
}

///|
test "adapter family mismatch cannot produce a corpus or reproduce a callback error" {
  let spec = invoice_spec()
  let source : Adapter = {
    family: spec.adapter,
    version: "1",
    invoke: _ => Err("FAMILY_MISMATCH"),
  }
  let corpus = arr(field(test_adapter_report(spec, 17, 1, source), "corpus"))
  let mut calls = 0
  let wrong : Adapter = {
    family: "orders",
    version: "1",
    invoke: _ => {
      calls += 1
      Ok({})
    },
  }
  for is_replay in [true, false] {
    let error = try {
      if is_replay {
        ignore(replay_adapter_report(spec, corpus, wrong))
      } else {
        ignore(test_adapter_report(spec, 17, 1, wrong))
      }
      "accepted"
    } catch {
      Invalid(s) => s
    }
    assert_true(error == "ADAPTER_FAMILY_MISMATCH" && calls == 0)
  }
}

///|
test "an empty callback error has a replayable and distinct signature" {
  let spec = invoice_spec()
  let missing : Adapter = {
    family: spec.adapter,
    version: "1",
    invoke: _ => Err(""),
  }
  let named : Adapter = {
    family: spec.adapter,
    version: "2",
    invoke: _ => Err("EMPTY_ERROR_CODE"),
  }
  let corpus = arr(field(test_adapter_report(spec, 17, 1, missing), "corpus"))
  for
    (adapter, status) in [(missing, "reproduced"), (named, "different_failure")] {
    let replay = replay_adapter_report(spec, corpus, adapter)
    let row = arr(field(replay, "results"))[0]
    assert_true(text(field(row, "status")) == status)
  }
}

///|
test "mutating the source enum after import cannot alter compiled validation" {
  let choices : Array[Json] = ["red"]
  let rule : Json = { "type": "string", "enum": Json::array(choices) }
  let ir = compile_schema(rule)
  let spec = load_spec({
    "name": "palette",
    "adapter_id": "echo",
    "input_schema": {
      "type": "object",
      "properties": { "color": rule },
      "required": ["color"],
    },
    "output_schema": rule,
  })
  let before = canonical(spec.input)
  choices[0] = "blue"
  obj(rule).remove("type")
  assert_true(validate_ir(ir, "red") is None)
  assert_true(validate_ir(ir, "blue") is Some(_))
  assert_true(canonical(spec.input) == before)
  assert_true(validate_ir(spec.input_ir, { "color": "red" }) is None)
  assert_true(spec.output is Some(o) && validate(o, "red") is None)
  assert_true(spec.output_ir is Some(o) && validate_ir(o, "red") is None)
}
