# src/rhosocial/user/_sources.py
"""DDL source registry.

Each capability module registers its sync model when imported, so the schema
aggregator knows exactly the classes the application opted into.  Registration
is by table name: an async twin maps the same table and is not registered
separately.
"""

from typing import Callable, Dict, List, Tuple, Type

# table name -> (domain, model class)
SOURCES: Dict[str, Tuple[str, Type]] = {}


def register_source(domain: str) -> Callable[[Type], Type]:
    """Class decorator: register a model as a DDL source for *domain*."""

    def decorator(model: Type) -> Type:
        SOURCES[model.table_name()] = (domain, model)
        return model

    return decorator


def all_sources() -> List[Type]:
    """Every registered model, in registration order."""
    return [model for _, model in SOURCES.values()]


def sources_by_domain() -> Dict[str, List[str]]:
    """``{domain: [table, ...]}`` over the current registrations."""
    out: Dict[str, List[str]] = {}
    for table, (domain, _) in SOURCES.items():
        out.setdefault(domain, []).append(table)
    return out


def models_for_domain(domain: str) -> List[Type]:
    """Every registered model in *domain*, in registration order."""
    return [model for registered, model in SOURCES.values() if registered == domain]


__all__ = [
    "SOURCES",
    "register_source",
    "all_sources",
    "sources_by_domain",
    "models_for_domain",
]
