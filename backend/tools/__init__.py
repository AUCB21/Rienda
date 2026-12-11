"""The model's local tools. Each module registers its tools with @guard.tool (schema next to the function); importing them fills TOOLS."""

from . import ask, read, recall, search, shell, web, write # noqa: F401 (imported for their @tool registrations)
from .guard import TOOLS  # noqa: F401
