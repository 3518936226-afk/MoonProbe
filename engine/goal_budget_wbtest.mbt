///|
fn nesting(leaf : Json, caps : Array[Int32]) -> Spec raise ProbeError {
  let mut rule = leaf
  for cap in caps {
    rule = if cap < 0 {
      { "type": "array", "items": rule }
    } else {
      { "type": "array", "items": rule, "maxItems": cap }
    }
  }
  load_spec({
    "name": "arrays",
    "adapter_id": "echo",
    "input_schema": {
      "type": "object",
      "properties": { "rows": rule },
      "required": ["rows"],
    },
  })
}

///|
fn require_goals(
  spec : Spec,
  count : Int32,
  leaves : Int32,
  depth : Int32,
) -> Unit raise {
  let r = generate_result(spec, 31, 200)
  let targets = arr(field(r.coverage, "targets"))
  let mut ptr = "/input_schema/properties/rows"
  for _ in 0..<depth {
    ptr += "/items"
  }
  let leaf_count = targets
    .filter(t => text(field(t, "schema_path")) == ptr)
    .length()
  assert_true(
    targets.length() == count && leaf_count == leaves,
    msg="expected \{count} goals and \{leaves} leaf goals, got \{targets.length()} and \{leaf_count}",
  )
  assert_true(arr(field(r.coverage, "excluded")).is_empty())
  assert_true(num(field(r.coverage, "eligible")) == count.to_double())
  assert_true(
    num(field(r.coverage, "uncovered")) + num(field(r.coverage, "covered")) ==
    count.to_double(),
  )
  let ids : Map[String, Bool] = Map([])
  for t in targets {
    let id = text(field(t, "id"))
    assert_false(ids.contains(id))
    ids[id] = true
  }
  for c in r.cases {
    assert_true(
      nodes(c.args) <= 512 && validate_ir(spec.input_ir, c.args) == c.expected,
    )
  }
}

///|
test "catalog traversal is independent of the 512-node budget for one input" {
  // Each row fans out to 2 × 3^4 × 2 leaf positions. This describes a
  // collection of many small inputs, not one expanded input.
  let spec = nesting({ "type": "boolean" }, [2, -1, -1, -1, -1, 2])
  require_goals(spec, 1786, 648, 6)
}

///|
test "duplicate LENGTH endpoints do not crowd later targets out of the catalog" {
  // 3 root goals, 121 array positions × 5, 243 leaf positions × 5.
  // A fixed-length string has only one positive length endpoint.
  let spec = nesting({ "type": "string", "minLength": 1, "maxLength": 1 }, [
    3, 3, 3, 3, 3,
  ])
  require_goals(spec, 1823, 1215, 5)
}

///|
test "a catalog that cannot fit must reject without silently dropping tasks" {
  let spec = nesting({ "type": "boolean" }, [-1, -1, -1, -1, -1, -1])
  let reported = try {
    ignore(generate_result(spec, 31, 1))
    "returned a partial catalog"
  } catch {
    Invalid(s) => s
  }
  assert_true(reported == "GOAL_BUDGET exceeds 2000 obligations", msg=reported)
}

///|
test "exactly 2000 distinct obligations fit, but a 2001st is refused" {
  // 2 root + 2 * (1 required + 121 * 4 array + 243 * 2 boolean)
  // + 17 * (1 required + 2 boolean) + 5 for one bounded integer.
  let mut nested : Json = { "type": "boolean" }
  for _ in 0..<5 {
    nested = { "type": "array", "items": nested }
  }
  let members : Map[String, Json] = Map([])
  members["a"] = nested
  members["b"] = nested
  members["n"] = { "type": "integer", "minimum": 0 }
  for i in 0..<17 {
    members["flag" + i.to_string()] = { "type": "boolean" }
  }
  let build = fn(open : Bool) -> Spec raise ProbeError {
    load_spec({
      "name": "exact-limit",
      "adapter_id": "echo",
      "input_schema": {
        "type": "object",
        "properties": Json::object(members),
        "required": keys(Json::object(members)),
        "additionalProperties": open,
      },
    })
  }
  let accepted = generate_result(build(true), 0, 1)
  assert_true(num(field(accepted.coverage, "eligible")) == 2000.0)
  assert_true(accepted.cases.length() == 1 && accepted.visited == 2000)
  let too_many = try {
    ignore(generate_result(build(false), 0, 1))
    false
  } catch {
    Invalid(s) => s == "GOAL_BUDGET exceeds 2000 obligations"
  }
  assert_true(too_many)
}
