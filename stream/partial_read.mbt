// SPDX-License-Identifier: MIT
// MoonBit port of partial-io 0.5.4, src/lib.rs and src/read.rs.
// https://github.com/sunshowers-code/partial-io/tree/d082d7d7859506d81752e688b3ac9f322af2c64c
// MIT License
//
// Copyright (c) The partial-io Contributors.
// Originally copyright (c) Facebook, Inc. and its affiliates.
//
// Permission is hereby granted, free of charge, to any person obtaining a copy
// of this software and associated documentation files (the "Software"), to deal
// in the Software without restriction, including without limitation the rights
// to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
// copies of the Software, and to permit persons to whom the Software is
// furnished to do so, subject to the following conditions:
//
// The above copyright notice and this permission notice shall be included in all
// copies or substantial portions of the Software.
//
// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
// IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
// FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
// AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
// LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
// OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
// SOFTWARE.

///|
/// One operation per read call. Limited caps the request, not the result.
/// Err raises the caller's own error without calling the source.
pub(all) enum PartialOp[E] {
  Limited(Int32)
  Unlimited
  Err(E)
}

///|
/// A script for one run. Create a fresh instance for each replay.
pub struct PartialRead[E] {
  priv ops : Array[PartialOp[E]]
  priv mut index : Int32
}

///|
/// Snapshot the operations. An explicit Limited(0) delegates a zero-byte
/// request, which some readers interpret as EOF.
pub fn[E] PartialRead::new(
  ops : Array[PartialOp[E]],
) -> PartialRead[E] raise StreamError {
  for op in ops {
    if op is Limited(n) && n < 0 {
      raise Invalid("negative read limit")
    }
  }
  { ops: ops.copy(), index: 0, }
}

///|
/// Unused operations, for checking that the intended fault was reached.
pub fn[E] PartialRead::remaining(self : PartialRead[E]) -> Int32 {
  self.ops.length() - self.index
}

///|
/// Pass the destination length and a reader that honors the supplied size.
/// Consume a step even when the underlying read raises. After the last
/// step all calls go straight through. The caller owns retries and offsets.
pub fn[E : Error, T] PartialRead::read(
  self : PartialRead[E],
  capacity : Int32,
  inner : (Int32) -> T raise E,
) -> T raise E {
  guard self.ops.get(self.index) is Some(op) else { return inner(capacity) }
  self.index += 1
  match op {
    Limited(n) => inner(capacity.min(n))
    Unlimited => inner(capacity)
    Err(error) => raise error
  }
}
