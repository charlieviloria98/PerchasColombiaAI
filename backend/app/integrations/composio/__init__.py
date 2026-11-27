"""Integración con Composio (ADR-022, ADR-023): publicación en Facebook e Instagram.

El único punto de salida a la red es ``core/http.py``. Con ``modo_real=false`` este paquete
no se invoca nunca (el registro de publicadores devuelve el simulador).
"""
