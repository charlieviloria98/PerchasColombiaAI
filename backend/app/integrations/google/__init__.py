"""Integración con Google (Fase 3): OAuth de escritorio, Drive, documento maestro y Calendar.

Todo el tráfico saliente pasa por ``app.core.http.SafeHttpClient`` (lista blanca de hosts y
protección contra SSRF). No se usan ``google-api-python-client`` ni ``google-auth``.
"""
