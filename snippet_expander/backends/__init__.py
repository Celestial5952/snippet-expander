"""Input backends: capture keystrokes and inject replacement text."""

from .base import InputBackend, FakeBackend, create_backend, available_backends

__all__ = ["InputBackend", "FakeBackend", "create_backend", "available_backends"]
