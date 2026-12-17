///|
fn enum_generation(rule : Json) -> Generation raise ProbeError {
  let spec = load_spec({
    "name": "palette",
    "adapter_id": "echo",
    "input_schema": {
      "type": "object",
      "properties": { "value": rule },
      "required": ["value"],
      "additionalProperties": false,
    },
  })
  generate_result(spec, 42, 64)
}

///|
test "positive string endpoints can be witnessed by actual enum members" {
  let report = enum_generation({
    "type": "string",
    "enum": ["red", "blue", "雪😀a"],
    "minLength": 3,
    "maxLength": 4,
  })
  let targets = arr(field(report.coverage, "targets"))
  for n in [3, 4] {
    let hits = targets.filter(t => {
      text(field(t, "rule")) == "LENGTH" &&
      text(field(t, "kind")) == "valid_" + n.to_string()
    })
    assert_true(
      hits.length() == 1,
      msg=canonical(field(report.coverage, "excluded")),
    )
    let at = num(field(hits[0], "case_index")).to_int()
    let value = text(field(report.cases[at].args, "value"))
    assert_true(
      value.char_length() == n && ["red", "blue", "雪😀a"].contains(value),
    )
  }
}

///|
test "a bounded seed sampler is not the entire enum complement" {
  let rules : Array[Json] = [
    {
      "type": "string",
      "minLength": 1,
      "maxLength": 1,
      "enum": ["x", "界", "😀", "y", "\n"],
    },
    { "type": "integer", "minimum": 1000, "enum": [1000] },
    { "type": "number", "maximum": -1000, "enum": [-1000] },
  ]
  for rule in rules {
    let report = enum_generation(rule)
    assert_true(
      report.cases.any(c => {
        c.expected == Some({ code: "ENUM", path: "/value", })
      }),
      msg=canonical(rule),
    )
  }
}

///|
test "an exhausted scalar domain does not acquire an impossible enum target" {
  let rules : Array[Json] = [
    { "type": "string", "maxLength": 0, "enum": [""] },
    { "type": "boolean", "enum": [true, false] },
    { "type": "integer", "minimum": 1, "maximum": 2, "enum": [1, 2] },
    { "type": "null", "enum": [null] },
  ]
  for rule in rules {
    let result = enum_generation(rule)
    assert_false(
      result.cases.any(c => {
        c.expected == Some({ code: "ENUM", path: "/value", })
      }),
    )
    let denied = arr(field(result.coverage, "excluded"))
    assert_true(
      denied.any(row => {
        text(field(row, "rule")) == "ENUM" &&
        text(field(row, "status")) == "not_applicable"
      }),
    )
  }
}

///|
test "length coverage measures Unicode scalars and respects genuine holes" {
  let report = enum_generation({
    "type": "string",
    "minLength": 1,
    "maxLength": 3,
    "enum": ["😀"],
  })
  let targets = arr(field(report.coverage, "targets"))
  assert_true(
    targets.any(t => {
      text(field(t, "kind")) == "valid_1" &&
      text(field(t, "status")) == "covered"
    }),
  )
  assert_false(targets.any(t => text(field(t, "kind")) == "valid_3"))
  assert_true(
    arr(field(report.coverage, "excluded")).any(t => {
      text(field(t, "kind")) == "valid_3" &&
      text(field(t, "reason")) == "excluded_by_enum"
    }),
  )
}

///|
test "the last available bounded integer and the 65th string are reachable" {
  let ints = Array::makei(64, i => Json::number(1000.0 + i.to_double()))
  let letters : Array[Json] = []
  for
    ch in "x界😀y\nABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuv0123456789!" {
    letters.push(Json::string(ch.to_string()))
  }
  assert_true(letters.length() == 64)
  let rules : Array[Json] = [
    { "type": "integer", "minimum": 999.5, "enum": ints },
    { "type": "string", "maxLength": 1, "minLength": 1, "enum": letters },
  ]
  for rule in rules {
    let report = enum_generation(rule)
    let targets = arr(field(report.coverage, "targets"))
    // A small run can leave the job uncovered. It must remain in the catalog.
    assert_true(
      targets.any(t => {
        text(field(t, "kind")) == "outside" && text(field(t, "rule")) == "ENUM"
      }),
    )
  }
}

///|
test "finite IEEE intervals at the supported limit are exhausted precisely" {
  let limit = 9007199254740991.0
  let rules : Array[Json] = [
    { "type": "integer", "minimum": limit, "enum": [limit] },
    { "type": "number", "maximum": -limit, "enum": [-limit] },
    {
      "type": "number",
      "minimum": 1.0,
      "maximum": next_float(1.0, true),
      "enum": [1.0, next_float(1.0, true)],
    },
  ]
  for rule in rules {
    let report = enum_generation(rule)
    assert_true(
      arr(field(report.coverage, "excluded")).any(t => {
        text(field(t, "rule")) == "ENUM" &&
        text(field(t, "status")) == "not_applicable"
      }),
      msg=canonical(rule),
    )
  }
}
