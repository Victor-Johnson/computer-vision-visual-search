# Deployment guide

[Back to the project](../README.md). Run all commands from the repository root.

## Docker on a VPS

Requires Docker Engine and Docker Compose v2. The image runs as UID 10001 and uses CPU-only libraries. No API key or paid service is needed. Start with approximately 2 GB RAM; measure your expected concurrency before raising traffic.

```bash
docker compose build
docker compose --profile setup run --rm prepare
docker compose up -d app
docker compose ps
curl -f http://127.0.0.1:8502/_stcore/health
```

The Docker app binds to **127.0.0.1:8502**, avoiding the housing app on port 8501. Inside the container, Streamlit still listens on **8501**; Nginx Proxy Manager uses that internal port over the shared Docker network. Dataset images and rebuildable feature caches live in the `visual-search-data` named volume. Restarts do not need network access. Avoid `docker compose down -v` unless you intend to delete that data.

For an offline archive on the VPS:

```bash
docker compose --profile setup run --rm \
  -v /absolute/path/to/msrc.zip:/input/msrc.zip:ro \
  prepare python src/utils/download_dataset.py --archive /input/msrc.zip
```

The health endpoint checks that Streamlit is serving; it does not prove dataset readiness. Confirm the gallery shows **591 photos** after preparation. Logs: `docker compose logs --tail=100 app`. The app shows a visitor-friendly error when data is missing instead of repeatedly rerunning. Run the preparation command above to restore the collection.

### Host-based Nginx

Use a dedicated hostname, such as `visual-search.example.com`, pointing at your VPS. Add the location block in [`deploy/nginx.conf`](nginx.conf) to your existing HTTPS server configuration and retain your certificate settings. It forwards to localhost:8502, supports WebSockets, and allows 10 MB image uploads with request overhead. Validate with `nginx -t` before reloading Nginx.

### Nginx Proxy Manager in Docker

Find the external Docker network already used by Nginx Proxy Manager and set its name:

```bash
export PROXY_NETWORK=your_existing_proxy_network
docker compose -f compose.yaml -f deploy/compose.npm.yaml up -d app
```

In Nginx Proxy Manager, create a Proxy Host:

| Setting | Value |
| --- | --- |
| Domain | Your dedicated hostname |
| Scheme | `http` |
| Forward hostname | `visual-search` |
| Forward port | `8501` |
| Websockets Support | Enabled |
| SSL | Request/select certificate; Force SSL |
| Advanced | `client_max_body_size 12m;` and `proxy_read_timeout 86400;` |

The provided override joins the existing proxy network with a stable alias. Both containers must be connected to that network. Use the same two Compose files for later up/down operations. No separate public port 8501 is needed. Streamlit's CORS/XSRF protections remain enabled.

### Automatic deployment with GitHub Actions

[`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml) deploys pushes to `main` and supports **Actions → Deploy to VPS → Run workflow** on `main`. It first runs the reusable CI workflow (also run on pull requests): Python 3.12 unit/Streamlit tests, a production Docker build, and desktop/mobile browser checks through Nginx using synthetic photos in an isolated volume. Test reports and container logs are retained for seven days. It then connects over SSH, fast-forwards the server checkout to the triggering commit, builds a commit-tagged image, prepares/reuses the dataset, and waits for Docker health and the public HTTPS health endpoint before reporting success. Deployments run one at a time; stale queued commits are skipped.

One-time server setup (as your deployment user):

```bash
git clone --branch main https://github.com/Victor-Johnson/computer-vision-visual-search.git ~/computer-vision-visual-search
```

Install Docker Engine and Compose v2 with `up --wait` support. The deployment user must have Docker access without interactive sudo, permission to write the checkout, and access to fetch the Git remote. Keep the checkout on `main` with no tracked local edits. Configure Nginx using the instructions above.

In **GitHub → Settings → Secrets and variables → Actions**, configure:

| Type | Name | Value |
| --- | --- | --- |
| Secret | `VPS_HOST` | Server IP or hostname |
| Secret | `VPS_USER` | SSH deployment user |
| Secret | `VPS_SSH_KEY` | Private SSH key whose public key is authorized on the VPS |
| Secret | `VPS_HOST_FINGERPRINT` | SHA256 SSH host-key fingerprint, obtained from your trusted server console |
| Variable | `VPS_DEPLOY_PATH` | Optional absolute checkout path; defaults to `/home/victor/computer-vision-visual-search` |
| Variable | `VPS_PORT` | Optional SSH port; defaults to `22` |
| Variable | `VPS_PROXY_NETWORK` | Existing Nginx Proxy Manager network; defaults to `proxy-network` for this deployment |
| Variable | `VPS_PUBLIC_URL` | Public HTTPS base URL; defaults to `https://visual-search.victorjohnson.dev` |

Get the host fingerprint from the VPS console with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256` and copy the `SHA256:…` field. The workflow uses the [SSH action's fingerprint and environment-variable options](https://github.com/appleboy/ssh-action/tree/v1.2.0).

This app needs no AWS or OpenAI credentials and no generated `.env` file. The workflow retains tagged images for manual rollback and preserves the dataset volume. Build or preparation failures stop before replacing the app. After replacement, a failed container or public health check logs diagnostics and attempts to restore the previous image, retaining the corrected proxy-network configuration. The workflow still fails after a successful rollback. Rollback preserves the dataset volume and does not reverse data or configuration migrations; incompatible future changes need a separate recovery plan. A first deployment has no previous image to restore. To roll back, use the previous successful commit as `IMAGE_TAG` with the instructions below. Adding this workflow alone does not deploy until it is pushed to GitHub and the server/secrets are configured.

### Updates and rollback

Tag builds rather than overwriting a known-good deployment. Set `IMAGE_TAG` to a commit identifier (or release name):

```bash
export IMAGE_TAG=release-1
docker compose build
docker compose up -d --no-build app
```

For an update, check out the new revision, use a new tag, build, and run the same commands. Check health and perform a sample search. For rollback, check out the previous deployment configuration, set `IMAGE_TAG` to its retained image tag, and run `docker compose up -d --no-build app`. Keep the named volume. Re-run preparation only when repairing data; restart the app after changing its dataset so its in-memory catalog is refreshed.

### Optional local Nginx smoke test

```bash
docker compose -f compose.yaml -f deploy/compose.smoke.yaml up -d proxy-smoke
VISUAL_SEARCH_URL=http://127.0.0.1:18501 python tests/browser_smoke.py
docker compose -f compose.yaml -f deploy/compose.smoke.yaml stop proxy-smoke
```

This exercises the WebSocket session and image upload path through a real local Nginx container. It does not provision or test a public TLS certificate.

### Production network and CI checks

The automated deployment is configured for this site’s Docker-based Nginx Proxy Manager. `scripts/deploy.sh` always includes `deploy/compose.npm.yaml` and validates the external network before changing the running container. For host-based Nginx, use the manual deployment instructions instead. The public health check detects proxy routing failures, but does not verify production dataset readiness; confirm a real search after deployment.

To repair the currently disconnected container without restarting it, run on the VPS:

```bash
docker network connect proxy-network computer-vision-visual-search-app-1
curl -f https://visual-search.victorjohnson.dev/_stcore/health
```

Push the workflow changes to enable the new pipeline. Configure the CI test job as a required status check in the repository branch rules if merges must be blocked on failure. Production deploys already depend on that job, including manual runs. CI uses synthetic photos and does not depend on the external dataset download.
