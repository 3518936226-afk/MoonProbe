///|
fn paid_spec() -> Spec raise ProbeError {
  load_spec({
    "name": "invoice",
    "adapter_id": "review",
    "input_schema": {
      "type": "object",
      "properties": { "paid": { "type": "boolean" } },
      "additionalProperties": false,
    },
    "output_schema": { "type": "boolean" },
  })
}

///|
fn paired_sample(spec : Spec) -> Array[Json] raise ProbeError {
  let original : Adapter = {
    family: "review",
    version: "1",
    invoke: _ => Ok(Json::null()),
  }
  arr(field(test_adapter_report(spec, 12, 1, original), "corpus"))
}

///|
test "a partial fix cannot pass when only the reduced example was repaired" {
  let spec = paid_spec()
  let entries = paired_sample(spec)
  assert_true(entries.length() == 1)
  assert_true(
    canonical(field(entries[0], "original_input")) == "{\"paid\":true}",
  )
  assert_true(canonical(field(entries[0], "reduced_input")) == "{}")
  let mut calls = 0
  let partial : Adapter = {
    family: "review",
    version: "2",
    invoke: args => {
      calls += 1
      if has(args, "paid") {
        Ok(Json::null())
      } else {
        Ok(Json::boolean(true))
      }
    },
  }
  let result = replay_adapter_report(spec, entries, partial)
  let row = arr(field(result, "results"))[0]
  assert_true(num(field(result, "failed")) == 1.0, msg=canonical(result))
  assert_true(calls == 2)
  assert_true(field(row, "input") == field(entries[0], "original_input"))
  assert_true(text(field(row, "status")) == "reproduced")
  assert_true(field(row, "actual_signature") == field(entries[0], "signature"))
  let again = test_adapter_report(spec, 12, 1, partial)
  assert_true(num(field(again, "failed")) == 1.0)
  let detail = field(row, "by_input")
  assert_true(field(detail, "reduced") == Json::null())
  assert_true(field(detail, "original") == field(row, "actual_signature"))
}

///|
test "a different failure on either input takes precedence over an unchanged failure" {
  let spec = paid_spec()
  let entries = paired_sample(spec)
  for original in [true, false] {
    let adapter : Adapter = {
      family: "review",
      version: "3",
      invoke: args => {
        if has(args, "paid") == original {
          Err("NEW_REASON")
        } else {
          Ok(Json::null())
        }
      },
    }
    let result = replay_adapter_report(spec, entries, adapter)
    let row = arr(field(result, "results"))[0]
    assert_true(
      text(field(row, "status")) == "different_failure",
      msg=canonical(result),
    )
    assert_true(
      text(field(field(row, "actual_signature"), "code")) == "NEW_REASON",
    )
    assert_true(has(field(row, "input"), "paid") == original)
  }
}

///|
test "duplicate schedules invoke the adapter once, invalid corpora not at all" {
  let spec = paid_spec()
  let entries = paired_sample(spec)
  assert_true(entries.length() == 1)
  let fields = obj(entries[0]).copy()
  fields["original_input"] = fields["reduced_input"]
  let mut calls = 0
  let fixed : Adapter = {
    family: "review",
    version: "4",
    invoke: _ => {
      calls += 1
      Ok(Json::boolean(false))
    },
  }
  let replay = replay_adapter_report(spec, [Json::object(fields)], fixed)
  assert_true(num(field(replay, "passed")) == 1.0 && calls == 1)
  let invalid = try {
    ignore(replay_adapter_report(spec, [entries[0], {}], fixed))
    false
  } catch {
    Invalid(_) => true
  }
  assert_true(invalid && calls == 1)
}
