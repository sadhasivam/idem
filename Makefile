# IDEM Lab deployment to a server you control (e.g. a DigitalOcean droplet, Ubuntu 22.04/24.04).
#
#   make deploy   HOST=root@203.0.113.10                          # HTTP by IP + login prompt
#   make deploy   HOST=root@203.0.113.10 DOMAIN=lab.example.com   # HTTPS (create DNS A record first)
#   make update   HOST=...      # rebuild + reinstall the app, keep the password
#   make status | logs | restart | stop | start | password   HOST=...
#
# The app runs as a systemd service bound to 127.0.0.1:8080; Caddy is the only public entry
# point (HTTPS when DOMAIN is set, plus a login prompt). Closing your SSH session does not stop
# it; it restarts on crash and on reboot. See deploy/README.md.

HOST      ?=
DOMAIN    ?=
LAB_USER  ?= reviewer
PY        ?= .venv/bin/python
SSH       ?= ssh
SCP       ?= scp
DEPLOY_FILES := deploy/remote-setup.sh deploy/idem-lab.service deploy/Caddyfile.template

.PHONY: help wheel deploy update status logs restart stop start password check-host

help:
	@sed -n '1,10p' Makefile

check-host:
	@test -n "$(HOST)" || { echo "Set HOST, e.g. make $(MAKECMDGOALS) HOST=root@203.0.113.10"; exit 2; }

wheel:
	mkdir -p dist
	rm -f dist/idem_er-*.whl
	$(PY) -m build --wheel --outdir dist
	$(PY) tools/check_wheel.py dist/idem_er-*.whl

deploy: check-host wheel
	$(SSH) $(HOST) 'mkdir -p /tmp/idem-deploy && rm -f /tmp/idem-deploy/*'
	$(SCP) dist/idem_er-*.whl $(DEPLOY_FILES) $(HOST):/tmp/idem-deploy/
	$(SSH) -t $(HOST) 'sudo IDEM_DOMAIN="$(DOMAIN)" IDEM_LAB_USER="$(LAB_USER)" bash /tmp/idem-deploy/remote-setup.sh /tmp/idem-deploy/$(notdir $(wildcard dist/idem_er-*.whl))'

update: deploy

status: check-host
	$(SSH) $(HOST) 'systemctl --no-pager status idem-lab caddy | head -n 30'

logs: check-host
	$(SSH) -t $(HOST) 'sudo journalctl -u idem-lab -f -n 100'

restart: check-host
	$(SSH) $(HOST) 'sudo systemctl restart idem-lab && systemctl is-active idem-lab'

stop: check-host
	$(SSH) $(HOST) 'sudo systemctl stop idem-lab && echo stopped'

start: check-host
	$(SSH) $(HOST) 'sudo systemctl start idem-lab && systemctl is-active idem-lab'

password: check-host
	$(SSH) -t $(HOST) 'sudo bash /opt/idem-lab/deploy/remote-setup.sh --password-only'
