"""Etapa 2 del login multicliente: cada cliente con su propia instancia, base y secretos.

- ``TenantContext``: lo que una instancia de cliente comparte con la plataforma (sesiones,
  clave CSRF, código de confirmación y cuentas).
- ``NamespacedSecretStore``: los secretos de cada cliente van en su propio espacio del
  Administrador de credenciales; solo las credenciales de la app de Google y la clave de
  Claude pueden heredarse de la plataforma.
- ``TenantHost``: el anfitrión ASGI que envía cada petición a la instancia del cliente que
  se está viendo. Perchas (cliente 1) sigue siendo la instancia de la plataforma.
"""
