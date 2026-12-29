use wasm_bindgen::prelude::wasm_bindgen;

#[wasm_bindgen]
#[must_use]
pub fn call(request: &str) -> String {
    planner_core::call(request)
}
