use pyo3::prelude::*;

#[pymodule]
mod _native {
    use pyo3::prelude::*;

    #[pymodule_export]
    const BUILD: &str = planner_core::BUILD;

    #[pyfunction]
    fn call(request: &str) -> String {
        planner_core::call(request)
    }
}
