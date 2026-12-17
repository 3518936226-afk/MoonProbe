///|
/// The supplied name is only a compatibility tag. The reference function and
/// domain always come from the caller and receive freshly owned bytes.
fn reference(
  hooks : Hooks,
  id : String,
  edit : Bool,
  json_mode : Bool,
) -> @stream.Reference raise @stream.StreamError {
  let domain = if edit { Some(fn(b) { accepts(hooks, b) }) } else { None }
  @stream.Reference::new(id, b => observer(hooks, b, []), domain?, json_mode~)
}

///|
#export_name("startCompare")
pub fn start_compare(
  data : Bytes,
  cuts : FixedArray[Int32],
  hooks : Hooks,
  id : String,
  edit : Bool,
  json_mode : Bool,
  shrink : Int32,
) -> Frame {
  let model = reference(hooks, id, edit, json_mode) catch {
    e => return completed(error(e))
  }
  let step = model.start_compare(
    data,
    cuts=Array::from_fixed_array(cuts),
    shrink~,
  ) catch {
    e => return completed(error(e))
  }
  advance(step, report => report.to_json())
}

///|
#export_name("startComparisonReplay")
pub fn start_comparison_replay(
  raw : String,
  hooks : Hooks,
  id : String,
  edit : Bool,
  json_mode : Bool,
) -> Frame {
  let model = reference(hooks, id, edit, json_mode) catch {
    e => return completed(error(e))
  }
  let step = model.start_verify(raw) catch { e => return completed(error(e)) }
  advance(step, result => result.to_json())
}

///|
#export_name("exactBudget")
pub fn exact_budget(
  data : Bytes,
  cuts : FixedArray[Int32],
  hooks : Hooks,
  id : String,
  edit : Bool,
  json_mode : Bool,
) -> String {
  let model = reference(hooks, id, edit, json_mode) catch {
    e => return error(e)
  }
  let amount = model.exact_budget(data, cuts=Array::from_fixed_array(cuts)) catch {
    e => return error(e)
  }
  let obj : Json = {
    "status": "BUDGET",
    "exactBudget": amount
    .map(n => Json::number(n.to_double()))
    .unwrap_or(Json::null()),
  }
  obj.stringify()
}
