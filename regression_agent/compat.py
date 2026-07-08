"""Small compatibility layer.

The spec asks for Pydantic models. In CI environments where Pydantic is already
installed, the models below inherit from it. The project also runs offline by
falling back to a tiny BaseModel-compatible subset used by the CLI and tests.
"""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any, Callable

try:  # pragma: no cover - exercised only when pydantic is installed.
    from pydantic import BaseModel as _PydanticBaseModel
    from pydantic import Field as _PydanticField

    class BaseModel(_PydanticBaseModel):
        def to_dict(self) -> dict[str, Any]:
            return self.model_dump(exclude_none=True)

    Field = _PydanticField

except ModuleNotFoundError:  # pragma: no cover - main path in this workspace.

    class _FieldInfo:
        def __init__(self, default: Any = None, default_factory: Callable[[], Any] | None = None):
            self.default = default
            self.default_factory = default_factory

        def value(self) -> Any:
            if self.default_factory is not None:
                return self.default_factory()
            return deepcopy(self.default)

    def Field(default: Any = None, *, default_factory: Callable[[], Any] | None = None, **_: Any) -> Any:
        return _FieldInfo(default, default_factory)

    class BaseModel:
        def __init__(self, **data: Any):
            annotations: dict[str, Any] = {}
            for cls in reversed(type(self).__mro__):
                annotations.update(getattr(cls, "__annotations__", {}))

            for name in annotations:
                if name in data:
                    value = data.pop(name)
                elif isinstance(getattr(type(self), name, None), _FieldInfo):
                    value = getattr(type(self), name).value()
                elif hasattr(type(self), name):
                    value = deepcopy(getattr(type(self), name))
                else:
                    value = None
                setattr(self, name, value)

            for name, value in data.items():
                setattr(self, name, value)

        @classmethod
        def model_validate(cls, value: Any) -> "BaseModel":
            if isinstance(value, cls):
                return value
            if isinstance(value, dict):
                return cls(**value)
            raise TypeError(f"Cannot validate {type(value)!r} as {cls.__name__}")

        def model_dump(self, *, exclude_none: bool = False, **_: Any) -> dict[str, Any]:
            def dump(value: Any) -> Any:
                if isinstance(value, BaseModel):
                    return value.model_dump(exclude_none=exclude_none)
                if isinstance(value, list):
                    return [dump(item) for item in value]
                if isinstance(value, dict):
                    return {key: dump(item) for key, item in value.items() if not (exclude_none and item is None)}
                return value

            output = {
                key: dump(value)
                for key, value in self.__dict__.items()
                if not key.startswith("_") and not (exclude_none and value is None)
            }
            return output

        def model_dump_json(self, **kwargs: Any) -> str:
            return json.dumps(self.model_dump(**kwargs), sort_keys=True)

        def to_dict(self) -> dict[str, Any]:
            return self.model_dump(exclude_none=True)
