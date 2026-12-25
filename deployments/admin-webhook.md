# Telegram webhook and admin Mini App

Polling runs the Telegram client only. The webhook process serves the bot, dashboard, API and subscription feed on one listener. Point the dashboard hostname at nginx on the VPS. Give it its own TLS virtual host so the default panel proxy never handles dashboard traffic.

Use the following settings in the service's private environment file (the example unit reads `/etc/vpn-bot.env`). Keep the existing bot token, admin IDs, database URL, payment and provisioner settings. Never commit the environment file.

```dotenv
VPN_BOT_ENV=production
VPN_BOT_UPDATE_MODE=webhook
VPN_BOT_PUBLIC_BASE_URL=https://admin-api.pyaephyoshan.it.com
VPN_BOT_SUBSCRIPTION_BASE_URL=https://vpn.pyaephyoshan.it.com
VPN_BOT_LISTEN_HOST=127.0.0.1
VPN_BOT_LISTEN_PORT=8787
```

Also set **VPN_BOT_WEBHOOK_SECRET** to a private random value (for example, 32 random bytes encoded as hex). Telegram sends it in the webhook secret header. Keep it out of URLs and logs. The public URL must be the HTTPS origin without a path. A CLI `--mode` flag overrides the environment. Run one webhook service for this token and stop any polling process during the switch. Startup registers `/telegram/webhook` with Telegram.

## nginx example

Use the actual certificate paths for this hostname. This dedicated host forwards all paths, including `/admin`, `/admin/static/`, `/admin-api/`, `/telegram/webhook` and `/sub/`. Keep the upstream on loopback. Preserve any old subscription host needed by previously issued links.

```nginx
server {
    listen 443 ssl;
    server_name admin-api.pyaephyoshan.it.com;
    ssl_certificate /etc/letsencrypt/live/admin-api.pyaephyoshan.it.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/admin-api.pyaephyoshan.it.com/privkey.pem;

    # Subscription URLs contain access tokens.
    access_log off;
    location / {
        proxy_pass http://127.0.0.1:8787;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header X-Telegram-Bot-Api-Secret-Token $http_x_telegram_bot_api_secret_token;
    }
}
```

## Checks for the operator

1. Check DNS, certificate coverage and `nginx -t` before activating the virtual host.
2. Check `http://127.0.0.1:8787/admin-api/health` on the VPS and then the public HTTPS equivalent. Expect JSON with webhook mode. A refused local connection means the listener is missing. A local success and public 502 points to nginx or upstream routing.
3. Check `/admin` and `/admin/static/app.js` return 200. An unauthenticated request to `/admin-api/summary` should return 401.
4. Open a fresh /admin menu in a private chat as a configured admin. Use the blue button to provide signed Telegram initData. If the page loads but access fails, verify admin IDs, bot identity, clock and forwarding of Authorization. Do not share raw initData.
