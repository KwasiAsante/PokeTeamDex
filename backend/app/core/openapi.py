"""OpenAPI helpers (#405): parameter schemas that render as dropdowns in /docs.

``WithJsonSchema`` only changes the published schema. Validation still comes
from the parameter's own type and constraints, so a route keeps answering bad
input exactly as it did before (e.g. its own 400 for ``gen=10``). Use them in
``Annotated[...]`` next to the ``Query``/``Path``::

    gen: Annotated[int | None, Query(description="..."), gen_schema()] = None
"""

from pydantic import WithJsonSchema

GENS = list(range(1, 10))


def gen_schema(default: int | None = None) -> WithJsonSchema:
    """A generation, 1–9, shown as a dropdown."""
    schema: dict = {"type": "integer", "enum": GENS}
    if default is not None:
        schema["default"] = default
    return WithJsonSchema(schema)


def enum_schema(values: list[str], default: str | None = None) -> WithJsonSchema:
    """A string from a fixed list, shown as a dropdown."""
    schema: dict = {"type": "string", "enum": values}
    if default is not None:
        schema["default"] = default
    return WithJsonSchema(schema)


def enum_list_schema(values: list[str]) -> WithJsonSchema:
    """A repeatable query parameter whose values come from a fixed list, shown
    as a multi-select."""
    return WithJsonSchema({"type": "array", "items": {"type": "string", "enum": values}, "default": []})
