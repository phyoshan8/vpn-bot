from aiohttp import web
from sqlalchemy.exc import SQLAlchemyError

from vpn_bot.services.key_views import KeyErrorResponse, key_history, key_page
from vpn_bot.services.manual_keys import KeyService

SERVICE = web.AppKey("key_service", KeyService)


def install_key_routes(app, settings, messenger, admin_key):
    app[SERVICE] = KeyService(settings, messenger)

    async def keys(request):
        service = request.app[SERVICE]
        action = request.match_info["action"]
        try:
            if action == "audit":
                async with service.factory() as session:
                    return web.json_response(dict(ok=True, audit=await key_history(session)))
            try:
                body = await request.json()
            except (ValueError, RecursionError):
                body = None
            if not isinstance(body, dict):
                raise KeyErrorResponse("Invalid request.")
            if action == "list":
                if (
                    set(body) - {"q", "page", "customer_id", "source", "sort", "status"}
                    or any(not isinstance(v, str) for k, v in body.items() if k not in ("customer_id", "page"))
                    or any(
                        type(body[k]) is not int or not 0 < body[k] < 2**63
                        for k in ("page", "customer_id")
                        if k in body
                    )
                ):
                    raise KeyErrorResponse("Invalid filters.")
                async with service.factory() as session:
                    return web.json_response(await key_page(session, **body))
            command = {"discover": service.discover, "preview": service.preview, "confirm": service.confirm}[action]
            return web.json_response(await command(request[admin_key], body))
        except KeyErrorResponse as exc:
            return web.json_response(dict(ok=False, error=exc.message), status=exc.status)
        except SQLAlchemyError:
            return web.json_response(dict(ok=False, error="Database unavailable. Check key audit."), status=503)
        except Exception:
            # Panel and Telegram exceptions can contain request URLs, IDs or credentials.
            return web.json_response(dict(ok=False, error="Service unavailable. Check key audit."), status=503)

    app.router.add_get("/admin-api/keys/{action:audit}", keys)
    app.router.add_post("/admin-api/keys/{action:list|discover|preview|confirm}", keys)
