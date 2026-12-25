from aiohttp.test_utils import TestClient, TestServer

from vpn_bot.config import Settings
from vpn_bot.web.server import create_web_app


async def test_vpn_host_allows_only_subscription_path():
    app = create_web_app(Settings(), None, None)
    async with TestClient(TestServer(app)) as client:
        assert (await client.get("/admin", headers={"Host": "vpn.pyaephyoshan.it.com"})).status == 404
        assert (await client.get("/sub/invalid", headers={"Host": "vpn.pyaephyoshan.it.com"})).status == 404


async def test_admin_host_redirects_old_subscription_links():
    app = create_web_app(Settings(), None, None)
    async with TestClient(TestServer(app)) as client:
        response = await client.get(
            "/sub/old-token?client=1", headers={"Host": "admin-api.pyaephyoshan.it.com"}, allow_redirects=False
        )
        assert response.status == 308
        assert response.headers["Location"] == "https://vpn.pyaephyoshan.it.com/sub/old-token?client=1"
