from typing import Optional
from fastapi import Depends, HTTPException, status

from ..utilidades.seguridad import obtener_usuario_actual
from ..modelos.usuario import Usuario


def _codigos_permisos(usuario: Usuario) -> set:
    if not usuario or not usuario.permisos:
        return set()
    codigos = set()
    for p in usuario.permisos:
        if isinstance(p, str):
            codigos.add(p)
        else:
            codigo = getattr(p, "codigo", None)
            if codigo:
                codigos.add(codigo)
    return codigos


def _codigo_rol(usuario: Usuario) -> Optional[str]:
    if not usuario or not usuario.rol:
        return None
    rol = usuario.rol
    if isinstance(rol, str):
        return rol
    return getattr(rol, "codigo", None)


def _verificar_cuenta_activa(usuario: Usuario) -> None:
    if not usuario or not usuario.activo:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La cuenta está inactiva. Contacta a un administrador.",
        )


def requiere_permiso(codigo_permiso: str):
    def dependencia(usuario_actual: Usuario = Depends(obtener_usuario_actual)) -> Usuario:
        _verificar_cuenta_activa(usuario_actual)

        if codigo_permiso not in _codigos_permisos(usuario_actual):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"No tienes permiso para realizar esta acción ({codigo_permiso})",
            )
        return usuario_actual

    return dependencia

