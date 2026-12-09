# Hosting the Official SpatialBlend Relay on Fly.io

SpatialBlend decouples heavy **Blender 5.3+** geometry/depsgraph execution (running locally on the Host artist's PC) from the stateless-friendly **WebSocket Relay** (`relay_server/relay.py`). Hosting the relay on Fly.io puts multiplayer sessions behind automatic port-`443` HTTPS/WSS (`wss://<your-app>.fly.dev`) so hosts and guests never need router port forwarding, self-signed certificates, or VPN workarounds.

---

## 1. Prerequisites
- Install the Fly CLI (`flyctl`): https://fly.io/docs/flyctl/install/
- Sign in:
  ```bash
  fly auth login
  ```

---

## 2. Deploy `relay_server/relay.py`

From the `relay_server/` directory of the SpatialBlend repository:

```bash
cd relay_server
```

1. Claim your unique app name (accept/customize `fly.toml`, or update `app = "..."` inside `relay_server/fly.toml`):
   ```bash
   fly launch --copy-config --no-deploy
   ```
2. Deploy the container:
   ```bash
   fly deploy
   ```
3. Verify the relay health endpoint:
   ```bash
   curl https://<your-app>.fly.dev/health
   ```
   Expected output includes `"status": "ok"`.

*(Optional)* If you want a single relay-wide password across all rooms, set a secret instead of using per-room host passwords:
```bash
fly secrets set SPATIALBLEND_PASSWORD="your-strong-shared-password"
```

---

## 3. Hosting a Blender Session Over Fly.io

1. Launch **SpatialBlend** and open **Network Config**.
2. Set **Role** to **`Host via Cloud Relay (Fly.io / Internet)`**.
3. Enter your relay URL:
   ```text
   wss://<your-app>.fly.dev
   ```
4. Set a unique **Room** name (e.g. `studio-alpha-1`) and an optional **Room Password** *(if left blank in Cloud Host mode, SpatialBlend generates one automatically)*.
5. Ensure **Self-Signed Cert** is unchecked (Fly.io serves a valid TLS certificate).
6. Click **`Start Cloud Host (Blender -> Relay)`**. Your local Blender instance connects outbound over `wss://` (port `443`) and registers the room's password and host moderation token automatically.
7. Click **`Copy Invite`** and paste the URL, room, and password into Discord `#session-lobby`.

---

## 4. Joining as a Collaborator

1. Open **Network Config** and set **Role** to **`Client (Join Remote Session)`**.
2. Paste the host's `wss://<your-app>.fly.dev` URL, **Room**, and **Room Password** (leave **Self-Signed Cert** unchecked), then click **`Connect`**.
