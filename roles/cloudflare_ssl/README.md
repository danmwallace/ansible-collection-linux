# danmwallace.linux.cloudflare_ssl

Obtains a Let's Encrypt certificate for the managed host using the
[Cloudflare DNS-01 challenge](https://certbot-dns-cloudflare.readthedocs.io/).
It installs the `certbot` CLI and the `certbot-dns-cloudflare` plugin, writes
the Cloudflare API token to `/root/.secrets/cloudflare.ini` (mode `0400`), then
runs `certbot certonly --dns-cloudflare` for the requested domain names.
Because validation happens over DNS, the host never needs ports 80/443
exposed. The role also enables and starts the certbot CLI package's own
systemd renewal timer, so certificates keep renewing without any further
Ansible runs.

Supports Ubuntu/Debian (apt) and Fedora Server (dnf).

## Requirements

- Ansible >= 2.16 (collection `requires_ansible`)
- Target host: Ubuntu/Debian or Fedora Server. On an image-based host (bootc,
  rpm-ostree) the role installs nothing (`cloudflare_ssl_install_packages`
  defaults to `false` there) and the **OS image must provide** `certbot` and
  the Cloudflare DNS plugin; see [Notes](#notes).
- A domain managed in Cloudflare, plus a Cloudflare API token scoped to **DNS
  edit** for that zone
- Outbound network access to Let's Encrypt and the Cloudflare API
- A molecule scenario (`molecule/default`) exists for this role, but firewalld/
  systemd-timer behavior aside, most of what it can verify in a container is
  package installation and the credentials file — the renewal timer itself is
  exercised on live hosts.

## Role Variables

Validated by `meta/argument_specs.yml`. All variables are prefixed with the role
name (`cloudflare_ssl_*`) per the workspace convention.

| Variable | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `cloudflare_ssl_email` | str | yes | _(none)_ | Email passed to `certbot --email` for the ACME account / expiry notices. **Supply from vault.** |
| `cloudflare_ssl_api_token` | str | yes | _(none)_ | Cloudflare API token with DNS edit scope; written into `cloudflare.ini`. **Supply from vault.** |
| `cloudflare_ssl_domains` | list | no | `["{{ inventory_hostname }}"]` | Names requested in the certificate. The **first entry** names the lineage (passed as `--cert-name`), so the certificate lands in `/etc/letsencrypt/live/<first entry>/`. |
| `cloudflare_ssl_manage_renewal_timer` | bool | no | `true` | Enable and start the packaged certbot renewal timer (`certbot-renew.timer` on RedHat-family, `certbot.timer` on Debian-family). Leave `true` unless another mechanism owns renewal. |
| `cloudflare_ssl_install_packages` | bool | no | `false` on image-based hosts (`ansible_facts.pkg_mgr == 'atomic_container'`), else `true` | Install the certbot packages with the `package` module. When `false`, the role only checks that `certbot` is on the `PATH` and fails naming it if not. |
| `cloudflare_ssl_debian_packages` | list | no | `[certbot, python3-certbot-dns-cloudflare]` | Apt packages installed on Ubuntu/Debian. |
| `cloudflare_ssl_fedora_packages` | list | no | `[certbot, python3-certbot-dns-cloudflare]` | Dnf packages installed on Fedora. |
| `cloudflare_ssl_expiry_push_url` | str | no | `""` | Uptime Kuma Push monitor URL without the query string. Non-empty turns on the [expiry push](#expiry-push); empty removes it again. **Supply from vault** (it carries the monitor's token). |
| `cloudflare_ssl_expiry_push_address` | str | no | `127.0.0.1:443` | `host:port` the served certificate is read from (Cockpit: `127.0.0.1:9090`). |
| `cloudflare_ssl_expiry_push_servername` | str | no | first entry of `cloudflare_ssl_domains` | SNI name sent when reading the certificate. |
| `cloudflare_ssl_expiry_push_warn_days` | int | no | `25` | Push `down` at or below this many days left. |
| `cloudflare_ssl_expiry_push_on_calendar` | str | no | `daily` | `OnCalendar` for the push timer (plus up to an hour of randomized delay). |

## Dependencies

None declared in `meta/main.yml`.

## Example Playbook

```yaml
- hosts: web
  become: true
  roles:
    - role: danmwallace.linux.cloudflare_ssl
      vars:
        cloudflare_ssl_email: "{{ vault_cloudflare_ssl_email }}"
        cloudflare_ssl_api_token: "{{ vault_cloudflare_ssl_api_token }}"
        cloudflare_ssl_domains:
          - "{{ inventory_hostname }}"
```

Keep the real values in an encrypted vault file and map them to the role's
input variables (as shown above):

```yaml
# group_vars/web/vault.yml (ansible-vault encrypted)
vault_cloudflare_ssl_email: "sysadmin@example.com"
vault_cloudflare_ssl_api_token: "your-cloudflare-dns-edit-token"
```

## What the Role Does

1. Asserts `cloudflare_ssl_email`, `cloudflare_ssl_api_token` and
   `cloudflare_ssl_domains` are all set.
2. Installs `certbot` and the Cloudflare DNS plugin — apt on Ubuntu/Debian,
   dnf on Fedora. With `cloudflare_ssl_install_packages: false` (the default
   on image-based hosts) it installs nothing and instead fails unless
   `certbot` is on the `PATH`.
3. Creates `/root/.secrets` (mode `0700`).
4. Renders `cloudflare.ini.j2` to `/root/.secrets/cloudflare.ini` (mode
   `0400`) containing the API token.
5. Runs `certbot certonly --dns-cloudflare --cert-name <cloudflare_ssl_domains[0]>
   --domains <cloudflare_ssl_domains joined>`, writing the certificate to
   `/etc/letsencrypt/live/<cloudflare_ssl_domains[0]>/`.
6. Enables and starts the packaged certbot renewal timer when
   `cloudflare_ssl_manage_renewal_timer` is `true`. In check mode against a
   host where the package task would have newly installed certbot, this task
   is skipped — the unit file does not exist yet for check mode to inspect,
   so real applies still install the package first and enable the timer.

## Expiry push

For a host Uptime Kuma can't reach to check its certificate itself (srv01, behind the management fence: the servers VLAN, where Kuma runs, can't open connections into management). Set `cloudflare_ssl_expiry_push_url` and a daily `certbot-expiry-push.timer` reads the certificate the host actually serves at `cloudflare_ssl_expiry_push_address` and pushes to a Kuma **Push** monitor:

- `up` with `<name> at <address>: N days left (expires YYYY-MM-DD)` while more than `cloudflare_ssl_expiry_push_warn_days` (25) are left;
- `down` with the same message at or below that, and `down` with `cannot read the certificate served at ...` when nothing answers there.

Reading the served certificate checks the outcome, so a failed renewal, a failed deploy hook (certbot logs it but still exits 0) and a service that never reloaded all show the same way: certbot renews at 30 days, so the monitor turns down about 5 days after a renewal should have happened. Create the monitor with a heartbeat interval of about 26 hours, so a timer that stops running also alerts. The run fails only when the push itself fails.

The push URL goes into `/etc/certbot-expiry-push.env` (root, `0600`); the script is `/usr/local/libexec/certbot-expiry-push`. Setting the URL back to `""` stops the timer and removes the units, script and settings file. Needs `openssl` (installed when `cloudflare_ssl_install_packages` is true) and `curl` on the `PATH`.

```yaml
cloudflare_ssl_expiry_push_url: "{{ vault_cloudflare_ssl_expiry_push_url }}"
cloudflare_ssl_expiry_push_address: 127.0.0.1:9090   # Cockpit
```

## Notes

- **Image-based hosts (bootc, rpm-ostree).** There `ansible_facts.pkg_mgr` is
  `atomic_container`, and the `package` module dispatches to
  `community.general.atomic_container`, which was removed in community.general
  13.0.0, so the install tasks would fail outright. Forcing
  `ansible_package_use: dnf5` doesn't help: `/usr` is read-only. So
  `cloudflare_ssl_install_packages` defaults to `false` on those hosts and
  **the image must provide** `certbot` and `python3-certbot-dns-cloudflare`.
  The role checks only for the `certbot` binary; a missing DNS plugin shows up
  as certbot's own "plugin does not appear to be installed" error at
  issuance. The default reads `ansible_facts.pkg_mgr`, so the play needs facts
  gathered (or set the variable explicitly).
- **On Fedora the renewal timer ships in the `certbot` package, not
  `python3-certbot`.** Installing only `python3-certbot` gives you the
  library and a `certbot-3` binary with no timer unit at all — the
  certificate is issued once and then silently never renews. This is exactly
  how srv01's Cockpit certificate expired: it was issued in 2025-08 and never
  renewed again. `cloudflare_ssl_fedora_packages` therefore installs
  `certbot`, and `cloudflare_ssl_manage_renewal_timer` enables its timer.
- **Issuance is idempotent, renewal is the timer's job.** The `certbot
  certonly` task is guarded by `creates: /etc/letsencrypt/live/<lineage>/cert.pem`,
  so it only ever runs once per lineage — a second Ansible run reports `ok`
  and does not touch the certificate. All subsequent renewal happens off the
  systemd timer (`certbot-renew.timer` / `certbot.timer`), independently of
  Ansible. To force re-issuance, remove that path on the target first.
- **`cloudflare_ssl_domains[0]` must match the consuming role's certificate
  name.** For Cockpit, that means `cloudflare_ssl_domains[0]` must equal
  `cockpit_hostname` — `danmwallace.linux.cockpit`'s deploy hook only acts
  when `$RENEWED_LINEAGE` equals its own `cockpit_letsencrypt_cert_path`. If
  the two names diverge, the hook's guard never matches and it silently does
  nothing on renewal.

## License

MIT
