# Sharing IDEM Lab from a DigitalOcean droplet

IDEM Lab has **no authentication of its own**. These scripts keep it on loopback and put
Caddy in front of it. Caddy adds a login prompt, and HTTPS when you have a domain. The app
runs as a systemd service, so it keeps running after you close SSH, restarts if it crashes,
and starts again when the droplet reboots.

```
browser ──HTTPS/HTTP──▶ Caddy :443/:80 (login prompt) ──▶ 127.0.0.1:8080 IDEM Lab (systemd)
```

## 1. Create the droplet
* Ubuntu 24.04 or 22.04. The smallest size works for a handful of reviewers; 2 GB RAM is
  more comfortable with several people running benchmarks at once.
* Add your SSH key when you create it.
* Optional, for HTTPS: point a DNS **A record** (e.g. `lab.example.com`) at the droplet's IP.

## 2. Deploy from your laptop (repo root)
```bash
make deploy HOST=root@<droplet-ip>                              # HTTP by IP
make deploy HOST=root@<droplet-ip> DOMAIN=lab.example.com       # HTTPS (recommended)
make deploy HOST=root@<droplet-ip> LAB_USER=fedex-review        # different login name
```
This builds the wheel, checks its contents, copies it to the droplet and runs
`deploy/remote-setup.sh` there. That script:
1. installs `uv`, Python 3.12 (managed by uv) and Caddy (official apt repository);
2. creates a `idem-lab` system user and installs `idem-er[web]` in `/opt/idem-lab/venv`;
3. installs and starts the `idem-lab` systemd service (`127.0.0.1:8080` only);
4. asks for a reviewer password. Leave it empty to generate one; it is shown once and stored
   only as a bcrypt hash;
5. writes `/etc/caddy/Caddyfile` (login prompt, security headers, `noindex`);
6. enables the firewall: SSH, 80 and 443 only. Port 8080 is never exposed.

Share the URL and the login with reviewers.

## 3. Day-to-day
```bash
make update   HOST=root@<ip>    # deploy a new build; keeps the password
make status   HOST=root@<ip>
make logs     HOST=root@<ip>    # follow the app log (Ctrl-C to stop following)
make restart  HOST=root@<ip>
make stop     HOST=root@<ip>    # take it offline (start again with: make start)
make password HOST=root@<ip>    # change the reviewer password
```
Closing your terminal or SSH session does **not** stop the app. Only `make stop`, or powering
off or destroying the droplet, does. After a power cycle it comes back automatically.

## Notes and limits
* **Use a domain if you can.** Without `DOMAIN` the site is plain HTTP, so the login travels
  unencrypted. Re-run `make deploy ... DOMAIN=...` at any time to switch; Caddy obtains and
  renews the certificate automatically.
* Everyone shares one app process; each browser tab has its own in-memory session. Benchmarks
  run one at a time per process (limited to 120 s).
* All bundled data is synthetic. Uploads are disabled, and the Opaque ID page uses a random
  per-tab key that is never shown or stored. Ask reviewers not to type real customer data into
  the free-text fields anyway: the app does not store it, but it is still sent to the server.
* The service runs as an unprivileged user with a read-only filesystem except
  `/var/lib/idem-lab`, a private `/tmp` and a 1 GB memory cap (`deploy/idem-lab.service`).
* Remove everything: `systemctl disable --now idem-lab caddy`, then delete `/opt/idem-lab`,
  `/var/lib/idem-lab` and `/etc/systemd/system/idem-lab.service`. Or simply destroy the
  droplet.
