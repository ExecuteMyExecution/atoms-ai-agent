from typing import Annotated

from fastapi import Depends, Header, Request

from atoms_api.core.observability import tenant_id_var
from atoms_api.services.auth import Principal


async def get_principal(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_atoms_tenant: Annotated[str | None, Header()] = None,
    x_atoms_user: Annotated[str | None, Header()] = None,
) -> Principal:
    principal = await request.app.state.authenticator.authenticate(
        authorization=authorization,
        requested_tenant=x_atoms_tenant,
        development_user=x_atoms_user,
    )
    # Every log line emitted while handling this request carries the tenant.
    tenant_id_var.set(principal.tenant_id)
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
