///|
/// Small standalone inputs for an SDK workspace. The full Python check
/// generates a larger function in its output directory only.
fn examples() -> Array[(Bytes, Array[Int32], Bool, Int32)] {
  [(b"AA", [1], true, 3), (b"AA", [1], true, 2), (b"A", [], false, 0)]
}
