"""Lazy import helpers for the CLI adapter and parser.

Registering every command handler and re-exporting its module used to import
doctor, hygiene, AI, installer and picker modules before ``--help`` or a
simple ``list`` could run.  These helpers defer those imports until the
handler is called or the exported name is read.
"""

from __future__ import annotations

from importlib import import_module


class LazyCallable:
    """Call ``module.attribute``, importing the module on first call.

    A module-level class (not a closure) so a parsed ``argparse.Namespace``
    holding one still pickles and deep-copies.
    """

    __slots__ = ("module_name", "attribute", "__name__", "__qualname__")

    def __init__(self, module_name: str, attribute: str) -> None:
        self.module_name = module_name
        self.attribute = attribute
        self.__name__ = attribute
        self.__qualname__ = attribute

    def resolve(self):
        return getattr(import_module(self.module_name, __package__), self.attribute)

    def __call__(self, *args, **kwargs):
        return self.resolve()(*args, **kwargs)

    def __reduce__(self):
        return (LazyCallable, (self.module_name, self.attribute))

    def __eq__(self, other) -> bool:
        return (isinstance(other, LazyCallable) and other.module_name == self.module_name
                and other.attribute == self.attribute)

    def __hash__(self) -> int:
        return hash((LazyCallable, self.module_name, self.attribute))

    def __repr__(self) -> str:
        return f"<lazy {self.module_name}.{self.attribute}>"


def lazy_callable(module_name: str, attribute: str) -> LazyCallable:
    """Return a callable that resolves ``module_name.attribute`` when called."""
    return LazyCallable(module_name, attribute)


class LazyCallables:
    """Attribute access returns (and reuses) :func:`lazy_callable` proxies.

    Dunder names are not proxied, so ``copy``, ``pickle`` and
    ``getattr(obj, "__x__", default)`` see ordinary missing attributes.
    """

    def __init__(self, module_name: str) -> None:
        self._module_name = module_name
        self._proxies: dict = {}

    def __getattr__(self, attribute: str):
        if attribute.startswith("__") and attribute.endswith("__"):
            raise AttributeError(attribute)
        try:
            return self._proxies[attribute]
        except KeyError:
            proxy = lazy_callable(self._module_name, attribute)
            self._proxies[attribute] = proxy
            return proxy

    def __reduce__(self):
        return (LazyCallables, (self._module_name,))


def lazy_exports(
    namespace: dict,
    package: str,
    modules: dict[str, str],
    attributes: dict[str, tuple[str, str]],
):
    """Build a PEP 562 module ``__getattr__`` for lazily imported exports."""

    def __getattr__(name: str):
        if name in modules:
            value = import_module(modules[name], package)
        else:
            try:
                module_name, attribute = attributes[name]
            except KeyError:
                raise AttributeError(
                    f"module {namespace['__name__']!r} has no attribute {name!r}"
                ) from None
            value = getattr(import_module(module_name, package), attribute)
        namespace[name] = value
        return value

    return __getattr__
