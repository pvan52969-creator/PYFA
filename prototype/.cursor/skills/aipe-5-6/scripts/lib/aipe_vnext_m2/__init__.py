"""AIPE vNext M2 shadow-only foundation namespace."""

from .kernel.binding import ShadowExecutionBinding
from .packaging.identity import DEVELOPMENT_IDENTITY
from .production.quick import start_quick_product
from .product.lightweight import start_lightweight_product

__all__ = ["DEVELOPMENT_IDENTITY", "ShadowExecutionBinding", "start_quick_product",
           "start_lightweight_product"]
