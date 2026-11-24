"""Integraciones de LinkHub: una carpeta por app, descubiertas automáticamente por app.core.registry.

Para sumar una app: creá ``app/integrations/<id>/`` con ``__init__.py`` que exponga ``INTEGRATION``
(ver ``app/sdk``), sus acciones en ``actions.py`` y opcionalmente ``icon.svg``. No hay que registrarla en
ningún otro lado. Las apps planificadas (sin implementar) van en ``_catalog.py``.
"""
