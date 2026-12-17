///|
test "direct validation rejects unsupported keywords" {
  let schema : Json = { "type": "string", "pattern": "^x$" }
  let violation = validate(schema, "y", path="/argument")
  assert_true(
    violation == Some({ code: "INVALID_SCHEMA", path: "/argument", }),
    msg=if violation is None {
      "accepted y despite unsupported pattern"
    } else {
      "wrong error or path"
    },
  )
}

///|
test "direct validation rejects unknown types instead of accepting null" {
  let schema : Json = { "type": "missing-type" }
  let v = validate(schema, Json::null())
  assert_true(
    v == Some({ code: "INVALID_SCHEMA", path: "", }),
    msg=if v is None {
      "unknown type accepted null"
    } else {
      "wrong error or path"
    },
  )
}

///|
test "one-sided fractional integer bounds beyond the default window" {
  let bounds : Array[(Json, Double)] = [
    ({ "type": "integer", "minimum": 1000.5 }, 1001.0),
    ({ "type": "integer", "maximum": -1000.5 }, -1001.0),
    ({ "type": "integer", "minimum": 99999.125 }, 100000.0),
    ({ "type": "integer", "minimum": 4503599627370495.5 }, 4503599627370496.0),
  ]
  for (rule, edge) in bounds {
    let spec = load_spec({
      "name": "edge",
      "adapter_id": "echo",
      "input_schema": {
        "type": "object",
        "properties": { "i": rule },
        "required": ["i"],
      },
    })
    let generation = generate_result(spec, 31, 8) catch {
      Invalid(details) => fail(details)
    }
    let valid = generation.cases.filter(c => c.expected is None)
    assert_true(valid.any(c => field(c.args, "i") == Json::number(edge)))
    for c in generation.cases {
      assert_true(validate_ir(spec.input_ir, c.args) == c.expected)
    }
  }
}

///|
test "optional key delimiters cannot merge distinct presence obligations" {
  let bool : Json = { "type": "boolean" }
  let spec = load_spec({
    "name": "pairs",
    "adapter_id": "echo",
    "input_schema": {
      "type": "object",
      "additionalProperties": false,
      "properties": { "a": bool, "a:b": bool, "b:c": bool, "c": bool },
    },
  })
  let g = generate_result(spec, 1, 64)
  let goals = arr(field(g.coverage, "targets")).filter(t => {
    text(field(t, "rule")) == "PAIRWISE"
  })
  assert_true(
    goals.length() == 24,
    msg="expected 24 pairwise targets, got " + goals.length().to_string(),
  )
  let ids : Map[String, Bool] = Map([])
  for goal in goals {
    let id = text(field(goal, "id"))
    assert_false(ids.contains(id))
    ids[id] = true
    assert_true(text(field(goal, "status")) == "covered")
  }
  for (x, y) in [("a", "b:c"), ("a:b", "c")] {
    for a in [false, true] {
      for b in [false, true] {
        assert_true(
          g.cases.any(c => {
            c.expected is None &&
            obj(c.args).contains(x) == a &&
            obj(c.args).contains(y) == b
          }),
        )
      }
    }
  }
}

///|
test "seeded arrays respect case budgets even when no maxItems is specified" {
  let spec = load_spec({
    "name": "budget",
    "adapter_id": "echo",
    "input_schema": {
      "type": "object",
      "required": ["rows"],
      "properties": {
        "rows": {
          "type": "array",
          "items": {
            "type": "array",
            "minItems": 60,
            "maxItems": 60,
            "items": {
              "type": "object",
              "required": ["x", "y"],
              "properties": {
                "x": { "type": "boolean" },
                "y": { "type": "boolean" },
              },
            },
          },
        },
      },
    },
  })
  let generation = generate_result(spec, 31, 64)
  for c in generation.cases {
    let size = nodes(c.args)
    assert_true(
      size <= 512,
      msg="unexpected " + size.to_string() + " nodes in " + c.category,
    )
    assert_true(byte_size(c.args) <= 65536)
  }
}

///|
test "legacy one-shot validation rejects unsupported keywords too" {
  let schema : Json = { "type": "integer", "multipleOf": 2 }
  let v = legacy_validate(schema, 3, path="/n")
  assert_true(
    v == Some({ code: "INVALID_SCHEMA", path: "/n", }),
    msg="legacy validator ignored multipleOf",
  )
}

///|
test "escaped string sizes count canonical UTF-8 bytes" {
  let escaped = String::make(1024, '\u{1}')
  let spec = load_spec({
    "name": "bytes",
    "adapter_id": "echo",
    "input_schema": {
      "type": "object",
      "required": ["v", "index"],
      "properties": {
        "v": {
          "type": "array",
          "minItems": 8,
          "items": { "type": "string", "enum": [escaped] },
        },
        "index": { "type": "integer" },
      },
    },
  })
  let g = generate_result(spec, 31, 24)
  for c in g.cases {
    let size = byte_size(c.args)
    assert_true(
      size <= 65536,
      msg="unexpected " + size.to_string() + " bytes in " + c.category,
    )
  }
}
