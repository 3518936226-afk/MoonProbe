///|
/// Parse untrusted JSON within the 32-container input limit. Scan delimiters
/// outside quoted strings before invoking the standard parser, whose depth
/// option is deprecated in RC1. Strings and escaped quotes do not add depth.
pub fn parse_bounded_json(raw : String) -> Json raise ProbeError {
  let mut depth = 0
  let mut quoted = false
  let mut escaped = false
  for c in raw {
    if quoted {
      if escaped {
        escaped = false
      } else if c == '\\' {
        escaped = true
      } else if c == '"' {
        quoted = false
      }
    } else if c == '"' {
      quoted = true
    } else if c == '{' || c == '[' {
      depth += 1
      if depth > 32 {
        raise Invalid("JSON nesting exceeds 32 containers")
      }
    } else if c == '}' || c == ']' {
      depth -= 1
    }
  }
  @json.parse(raw, reject_duplicate_keys=true, preserve_number_repr=true) catch {
    e => raise Invalid("invalid JSON: " + e.to_string())
  }
}
