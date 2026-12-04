# The native extension is built by maturin into this package as the submodule
# ka3005p.ka3005p (python-source = "python" in pyproject.toml). It must be
# imported relatively: "from ka3005p import ..." would import this very
# package again and fail with a circular import.
from .ka3005p import PowerSupply

__all__ = ["PowerSupply"]
