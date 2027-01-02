# Changelog

All notable changes to this collection will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this collection adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.4.0] - 2027-01-02

### Added

- `mikrotik_backup`: `mikrotik_backup_drift_ignore` (default `[]`) lists extended regexes; export lines matching one are left out of the drift comparison. RouterOS 7.25.3 prints the default `/system gps set set-system-time=no` on some nights only, which gave home-01 a false drift alert and a recovery on 2027-01-01 and 01-02; `'^/system gps '` silences it. The default scenario checks that a change in an ignored line alone pushes up, and that a real change next to an ignored one is still reported without it.

## [2.3.0] - 2026-12-25

### Added

- `cloudflare_ssl`: an opt-in expiry push for hosts Uptime Kuma can't reach to check themselves (such as one behind a management fence). A non-empty `cloudflare_ssl_expiry_push_url` installs a daily `certbot-expiry-push.timer` that reads the certificate the host serves (`cloudflare_ssl_expiry_push_address`, default `127.0.0.1:443`) and pushes `up` while more than `cloudflare_ssl_expiry_push_warn_days` (25) are left, `down` at or below that or when no certificate can be read. Checking the served certificate catches a failed renewal and a failed deploy hook alike (certbot exits 0 when a deploy hook fails). Setting the URL back to empty removes the timer, units, script and settings file.

### Tests

- `cloudflare_ssl`: molecule serves generated 90-day and 10-day certificates with `openssl s_server` to a stand-in Kuma and checks the up, down and unreadable pushes, that a failed push fails the run, that the settings file is root-only, and that disabling removes everything. Converge enables the push, so idempotence covers it.

## [2.2.0] - 2026-12-24

### Added

- CI: a `molecule` job runs the roles' molecule scenarios on every push to `main` and every PR, one matrix entry per `roles/<role>/molecule/<scenario>` with `fail-fast` off. A PR runs only the scenarios of roles it touches (and of roles that call a touched role by FQCN); changes to `galaxy.yml`, `plugins/`, `.config/molecule/`, the workflow or `.github/scripts/molecule_matrix.py` run them all. Podman runs rootful and without AppArmor confinement on the runner (the Fedora dev hosts have none either), since the scenarios boot systemd in (some privileged) containers. Until now molecule only ran locally.
- `mikrotik_backup`: an opt-in config drift check,
  `mikrotik_backup_drift_check` (default `false`) with its own Uptime Kuma
  push, `mikrotik_backup_drift_kuma_push_url`. After the pull, each
  device's `.rsc` is compared with the previous day's, ignoring the export's
  header comments (the date and RouterOS version line changes every night)
  and section order (a RouterOS upgrade reorders the whole export), while
  keeping the order inside a menu such as `/ip firewall filter`. A change
  pushes `status=down` naming the devices, changed line counts and menus,
  and writes the unified diff to the journal and to
  `<identity>-<YYYYMMDD>.rsc.diff` (`0600`). No change, or no previous
  export to compare with, pushes `status=up`, so a deliberate change gives
  one down alert that clears the next night. The pull's exit status and the
  freshness push are unchanged. `*.rsc.diff` files are pruned with the
  backups.
- `restic_backup`: a SQLite guard. After each backup the run looks for
  SQLite files (`*.db`, `*.sqlite`, `*.sqlite3` with a SQLite header) under
  `restic_backup_paths` that the new snapshot lacks and no
  `restic_backup_sqlite_dbs` dump covers, such as a new app's database
  dropped by a `**/*.db*` exclude. restic itself says which files the
  snapshot holds (`restic ls`), so the check follows the real exclude
  rules. The run still exits 0, but logs each file and pushes
  `status=down` to Uptime Kuma with a message naming them. New
  `restic_backup_sqlite_ignore` (default `[]`) lists globs for databases
  that are deliberately not backed up. **Behaviour change:** a host that
  already has such a gap (for example a home directory with SQLite files
  under an excluded cache or container storage directory) turns its Kuma
  monitor red on the first run after the upgrade, until the files are
  dumped or ignored.

### Fixed

- Molecule: `raspberry_pi_network_toolkit` verify no longer asserts literal Portainer, Netdata, Uptime Kuma, socket-proxy and testssl.sh versions; it reads them from the role's `defaults/main.yml`, so a Renovate bump keeps verify passing. The Netdata (`v2.13.0`) and Uptime Kuma (`2.5.12`) literals were already stale against the defaults on `main`.

### Tests
- `mikrotik_backup`: the molecule scenario covers the drift check with no
  previous export, an unchanged configuration exported with another header
  and section order, a changed one (firewall rule order and a removed
  line), and a failed pull, which still sends the drift push but not the
  freshness one.
- `restic_backup`: the molecule scenario runs a stand-in Kuma and checks
  that an excluded, undumped database pushes `status=down` naming it (and
  one inside an excluded directory), that ignored, non-SQLite, dumped and
  normally backed-up files are not reported, that a long list is cut, and
  that covering every database pushes `status=up` again.

## [2.1.0] - 2026-12-24

### Added

- `restic_backup`: `restic_backup_prune_max_age_days` (default `0`, off).
  Above `0`, a run also prunes and checks when
  `/var/lib/restic-backup/last-prune` is at least that many days old, or
  missing or unparseable, whatever the weekday. For roaming hosts that miss
  `restic_backup_prune_weekday`: before, a laptop asleep or away every
  Sunday never pruned or checked its repository, with no alert. The weekday
  rule and the once-a-day guard are unchanged.

### Changed

- `restic_backup`: the role now fails early unless `restic_backup_password`
  is letters and digits only (`^[A-Za-z0-9]+$`). The rule was documented
  but not enforced; the value is written unquoted into a systemd
  `EnvironmentFile`, where spaces, `#` or quotes change the parsed
  password. **Potentially breaking:** a play whose password contains any
  other character now stops at "Assert the restic password uses only
  letters and digits". Change the repository password (`restic key add`,
  then `restic key remove` for the old key) before upgrading.
- `restic_backup`: the service unit's "do not add" comment now also names
  `ProtectProc=`. With `ProtectProc=invisible`, `/proc/1` is unreadable and
  the run script's private-namespace guard would pass outside a private
  mount namespace.

### Fixed

- `mikrotik_backup`: the README's device bootstrap created the `backup` group
  with `ssh,ftp,read`, which RouterOS refuses `.backup` downloads to, so every
  pull failed with `Permission denied`. It now adds `sensitive`, uses
  `/user ssh-keys add key=` and a generated random password, and a new note
  explains what `sensitive` exposes. Documentation only; the role is unchanged.

### Tests

- `restic_backup`: the molecule scenario now leaves a stale read-only
  snapshot behind before an unreachable run and before a reachable one,
  and asserts both remove it (the reachable one then backs up). The fake
  `btrfs` refuses to snapshot onto an existing path, as the real one does
  with a leftover read-only snapshot. It also covers prune by age (a
  10-day-old or unparseable stamp prunes, a 2-day-old one doesn't) and the
  password format check.

## [2.0.1] - 2026-11-26

### Fixed

- `raspberry_pi_network_toolkit`: `--check` failed at the testssl.sh task on
  hosts whose clone predates the project's move to `github.com/testssl`
  ("couldn't find remote ref v3.2.5"). The old `drwetter/` URL does not serve
  the newer release tags, and in check mode the git module queries the
  existing origin instead of re-pointing it. Origin is now set with
  `community.general.git_config` first, which check mode reports as changed;
  the checkout is skipped only in that one check run. Real runs were not
  affected. The molecule scenario now runs the whole role under `--check`
  against a converged host with the old origin.

## [2.0.0] - 2026-11-26

Major release because of the breaking `cockpit` allowlist change below (#39).

### Changed

- `cockpit`: `cockpit_allowed_cidrs` now scopes TCP 9090 on both backends: one firewalld
  rich rule per CIDR (RedHat family; `family=ipv6` for IPv6 CIDRs) or one UFW allow rule
  per CIDR (Ubuntu). **Breaking:** with no CIDRs the role now fails before changing
  anything, on Ubuntu and RedHat-family hosts, instead of opening 9090 to `10.0.0.0/8`
  (UFW) or leaving firewalld's zone-wide `cockpit` service open to every source (#21, #23).
- `cockpit`: on Ubuntu, the `9090/tcp ALLOW 10.0.0.0/8` UFW rule the old default created is
  removed unless `10.0.0.0/8` is in the allowlist.
- `raspberry_pi_network_toolkit`: image and version pins raised to the latest
  upstream releases (#18, #25, #26).
  - `portainer_version` 2.39.4 → 2.39.9, the newest release of the 2.39 LTS
    line the role tracks (#44); moving to the 2.45 LTS line will be a
    deliberate bump. Portainer migrates its database on start; back up
    `portainer_data` first.
  - `netdata_version` v2.5.3 → v2.13.0.
  - `uptime_kuma_version` 2.4.0 → 2.5.12.
  - `portainer_socket_proxy_version` "0.4.2" → "3.4@sha256:027f9fa5…". The
    old value named a tag that doesn't exist on ghcr.io, so a fresh deploy
    failed to pull. Upstream publishes no versioned tags after v0.6.0, so the
    floating `3.4` tag is now pinned to its multi-arch image index digest
    (amd64, arm64, arm/v7). Entrypoint, HAProxy config, port and environment
    variables are unchanged from v0.5.0, whose additions over 0.4.2 are opt-in.
  - `docker_compose_version` v5.5.0 → v5.8.0 (informational; the role
    installs the distribution's `docker-compose-plugin`).
  - The compose template no longer carries its own fallback pins; it uses the
    role defaults only.
- `raspberry_pi_network_toolkit`: Portainer is back on a read-write
  `/var/run/docker.sock` by default (#44). 1.12.0 moved it behind the
  `POST=0` socket proxy, which refuses every write, so Portainer could no
  longer start, stop or deploy anything; it also set `DOCKER_HOST`, which
  Portainer ignores. The new `raspberry_pi_network_toolkit_portainer_docker_access`
  (`socket` | `proxy`) chooses; `proxy` now passes `-H tcp://socket-proxy:2375`
  so a fresh Portainer really uses the proxy, read-only. Netdata stays on the
  proxy. See the role README for the trade-off.
- `raspberry_pi_network_toolkit`: testssl.sh is checked out at the release tag
  in `raspberry_pi_network_toolkit_testssl_version` (default `v3.2.5`) from
  its new home, `github.com/testssl/testssl.sh`, with `force: true`. An
  existing clone on another branch (rpi-toolkit was on `3.3dev`) moves to the
  tag; local edits in the checkout are discarded.
- `raspberry_pi_network_toolkit`: removed `vars/main.yml`. It held an unused
  copy of the compose services under the play-wide name `services`, which no
  longer matched the template.
- `tailscale`: the apt signing key is downloaded from Tailscale's
  `<release>.noarmor.gpg` and pinned by the new `tailscale_apt_key_checksum`.
  A host whose keyring came from an older release of this role (armored key)
  gets the binary key once, reported as changed.

### Added

- `cockpit_manage_firewall` (default `true`): set `false` to skip the allowlist check and
  every firewall task when something else scopes 9090.
- `raspberry_pi_network_toolkit_portainer_docker_access` (default `socket`),
  `raspberry_pi_network_toolkit_testssl_version` (default `v3.2.5`) and
  `tailscale_apt_key_checksum`.
- Molecule scenarios for `raspberry_pi_network_toolkit` (Docker runs inside
  the test container: the stack is deployed, Portainer runs and removes a
  container through its API, the proxy is checked to refuse writes, Netdata
  names containers through it, and the proxy mode is tested read-only) and
  `tailscale` (starts from a host set up by Tailscale's install docs).

### Deprecated

- `cockpit_allowed_cidr` (singular): no longer defaults to `10.0.0.0/8`. If set, it is
  appended to `cockpit_allowed_cidrs` and a deprecation notice is printed.

### Fixed

- `mikrotik_backup`, `cloudflare_ssl`: no longer fail on image-based hosts
  (bootc, rpm-ostree), the same way `restic_backup` was fixed in 1.9.0 (#31).
  There `ansible_facts.pkg_mgr` is `atomic_container`, and the roles'
  `package` tasks dispatched to `community.general.atomic_container`, which
  community.general 13.0.0 removed. The new `mikrotik_backup_install_packages`
  and `cloudflare_ssl_install_packages` (default: `false` when `pkg_mgr` is
  `atomic_container`, else `true`) skip the installs; the roles then check
  that `sftp` / `ssh` (mikrotik_backup) or `certbot` (cloudflare_ssl) are on
  the `PATH` and fail naming what the OS image must provide.
- `tailscale`: "Download Tailscale GPG signing key" reported changed under
  `--check` on every run, and a real run would have broken apt on hosts set up
  from Tailscale's docs (#44). The role fetched the ASCII-armored
  `<release>.gpg` into `/usr/share/keyrings/tailscale-archive-keyring.gpg`,
  replacing the binary keyring there, after which `apt-get update` failed.
  Separately, `get_url` without a checksum only sends HEAD in check mode and
  always reports changed. The key was not rotated.
- `raspberry_pi_network_toolkit`: `version: v3.2` for testssl.sh named a tag
  that doesn't exist, so the task failed or reported changed on every run.
- `raspberry_pi_network_toolkit`: installs `bsdextrautils`; testssl.sh refuses
  to start without `hexdump`, which minimal images lack.

## [1.12.0] - 2026-11-16

### Added

- `mcp_gate`: an optional `mcp-ops` account (`mcp_gate_ops_keys`, `mcp_gate_ops_user`) for the gate's `ops` mode (homelab-mcp 0.3.0): `vm-start` and `vm-shutdown` (ACPI) for the VMs in `mcp_gate_ops_vms` only. It's in `libvirt`; its forced command and the allowlist are its limit. `mcp-ro` is unchanged and still refused membership of `libvirt`. Emptying `mcp_gate_ops_keys` removes `mcp-ops` and its home, so revoking leaves no working key.

## [1.11.0] - 2026-11-15

Deferred minors from the personal-layer reviews (piece 2).

### Added

- `syncthing_config_dir`: where the user's Syncthing keeps `config.xml` and its keys. The default, `~/.local/state/syncthing`, is unchanged.
  - Set it to `~/.config/syncthing` for an identity made by an older Syncthing, which Syncthing still uses from there.
  - Before, such a host got a `generate` that created nothing (its `creates:` looked in the default place) and then had its pairing skipped silently, reported as success.
  - `syncthing generate` and `syncthing device-id` now get `--home` set to this directory.
- `syncthing`: `meta/argument_specs.yml`, declaring every variable.

### Changed

- `git_repo_sync`: an `interval` that doesn't divide 60 (e.g. `7min`) is refused, naming the repo and the intervals that work. `OnCalendar=*:0/N` restarts at :00 every hour, so `7min` left a 4-minute last gap.
- `git_repo_sync`: the login script now sends a desktop notification, not just a journal line, when:
  - `after_pull` fails, such as a claude-config `apply` that refuses because a local file is in the way;
  - the fetch fails after origin answered `ls-remote`, so the failure isn't just being offline.
- `mcp_gate` molecule: the test image moves to Fedora 44. Fedora 42 reached end of life on 2026-05-27 (#34).
- `git_repo_sync` and `syncthing` molecule: the test containers run `privileged` (still rootless). On podman 5.8 with kernel 7.2, a user manager no longer starts in an unprivileged container ("Failed to allocate manager object: Permission denied"), with Fedora 42 and 44 images alike.

### Fixed

- `git_repo_sync`: a repo dropped from `git_repo_sync_repos` no longer leaves its units behind.
  - Its timer, both wants links and its `~/.config/git-repo-sync/<name>.env` are removed, and its timer is stopped when the user's systemd is running.
  - Only this role's names (`git-repo-sync@<name>.*`) are matched; the clone and its deploy key stay.
- `git_repo_sync` molecule: the negated checks in `verify.yml` (`! test -e ...`) could never fail, because `set -e` ignores a command negated with `!`. They now end in `|| exit 1`.
- `git_repo_sync`: `tests/test-sync.sh` removes its temporary directories.

## [1.10.1] - 2026-11-15

### Fixed

- `mcp_gate`: a first `--check` run on a controller failed with "Could not find or access … gate/mcp-gate".
  - Cause: the controller-side `git` clone doesn't run in check mode, so the copy that follows had no file.
  - The clone now runs in check mode too; it only writes the controller's cache.
  - The read-only `id` check now also runs in check mode, and on a new host, where the account doesn't exist yet, it passes.
- `mcp_gate`: the account no longer gets `/etc/skel` files it owns (`.bashrc`, `.bash_profile`, `.bash_logout`).
  - sshd runs the forced command through bash, and the user manager reads `~/.config`. So code written to those files would run before or beside the gate.
  - The account is now created without a skeleton, and the home keeps only `.ssh`, so 1.10.0's files are removed.
  - Found by the final review of agentic OS piece 3, step 5.

### Added

- `mcp_gate_cache_dir`: where the controller keeps the clones. The default, `~/.cache/mcp-gate`, is unchanged.
- The molecule scenario now clones a local tagged repo, as a real run does, and checks a `check` run on a fresh container.

## [1.10.0] - 2026-11-15

### Added

- `mcp_gate`: a new role for a read-only SSH forced-command gate on a libvirt host.
  - It installs `gate/mcp-gate` from a pinned `homelab-mcp` ref, as `/usr/local/libexec/mcp-gate`, together with `/etc/mcp-gate.json`.
  - It creates an account (`mcp-ro`) whose only keys carry `command="/usr/local/libexec/mcp-gate ro",restrict`. The account is in `systemd-journal`, and the role refuses to run if it's in `libvirt`.
  - The gate accepts five read verbs (`vms`, `vm-info`, `failed-units`, `journal`, `host`) and reads libvirt through the read-only socket.
  - A molecule scenario proves the refusals.

## [1.9.0] - 2026-11-14

### Fixed

- `restic_backup`: no longer fails on image-based hosts (bootc,
  rpm-ostree). There `ansible_facts.pkg_mgr` is `atomic_container`, and the
  role's `package` tasks dispatched to the deprecated
  `community.general.atomic_container` module ("missing required arguments:
  backend, image"). The new `restic_backup_install_packages` (default:
  `false` when `pkg_mgr` is `atomic_container`, else `true`) skips the
  installs; the role then checks that `restic` (and `sqlite3` / `btrfs` when
  used) is on the `PATH` and fails naming what the OS image must provide.

## [1.8.0] - 2026-11-12

### Added

- `git_repo_sync`: one GitHub deploy key per repo, a clone through a
  role-owned ssh config (`~/.ssh/git-repo-sync.conf`, read via
  `core.sshCommand`), and a per-repo login service that either pulls
  (fast-forward only, skipped when the clone is dirty) or syncs (commit,
  fetch, rebase only when origin moved, push). It never forces: offline, a
  rebase/merge/cherry-pick in progress or an unmerged index is a quiet skip,
  and a conflict aborts the rebase, undoes the sync's own commit and sends a
  desktop notification. An optional timer (`interval`) syncs between logins,
  and per-repo `git_exclude` lines go into `.git/info/exclude`. The play
  stops with the `gh repo deploy-key add` commands when GitHub doesn't know a
  key yet. Covered by `tests/test-sync.sh` (16 cases) and a molecule
  scenario with a check-mode step and idempotence.
- `syncthing`: a user's Syncthing paired with an always-on hub (a NAS, say),
  both sides configured through the REST API: the hub at a fixed address,
  global discovery and relays off, each folder shared with the hub with a
  managed `.stignore` block. It reads before it writes, never moves an
  existing folder, refuses overlapping folders, reports changes in check
  mode, and keeps every API key out of the output at any verbosity
  (`tests/check-verbose-log.sh`). A CA-signed hub certificate is validated
  normally; only a self-signed one is pinned. Molecule runs a laptop and a
  stand-in HTTPS hub and checks that a file actually syncs.

### Changed

- `community.general` floor raised from 8.0.0 to 8.1.0 for
  `community.general.git_config_info`, used by `git_repo_sync`.

## [1.7.0] - 2026-11-09

### Added

- `nm_bridge`: declare NetworkManager bridge connections and their ethernet or VLAN
  ports from one `nm_bridge_bridges` list. Profiles are persisted with `nmcli con
  modify` (via `community.general.nmcli`, so existing UUIDs survive) and applied
  with `nmcli device reapply`; the role never runs `con up` on an active bridge,
  because recreating the kernel device orphans every libvirt tap attached to it.
  Written to capture srv01's hand-made `virbr0` (static management address) and
  L2-only `vlan70` bridges after a DHCP lease failure on 2026-09-28 recreated
  `virbr0` and took two guests offline.
- `restic_backup`: a `restore` entry point (`include_role` with
  `tasks_from: restore`) restores the contents of a path in a named snapshot
  into a target directory through the role's own SSH alias and key. It skips
  the `security.selinux` xattr and relabels with `restorecon` instead of
  switching SELinux to permissive, can `chown -R` the result, and fails when
  restic fails or when the restore matched no files (restic exits 0 then).
  Covered by the molecule scenario: path mapping, a subset restore with an
  owner, an include that matches nothing, a missing snapshot, and a restore
  with no snapshot named.
- `restic_backup`: `restic_backup_timer_enabled` (default `true`). `false`
  installs the units with the timer disabled and stopped, for a reinstalled
  host whose home has not been restored yet.
- `restic_backup` README: "Restoring" and "Reinstalling a host".

## [1.6.1] - 2026-09-26

### Fixed

- `cloudflare_ssl`: `--check` against a host that does not yet have `certbot`
  installed failed at the renewal timer task (`Could not find the requested
  service certbot-renew.timer: host`), because check mode only reports the
  package install rather than performing it, so the unit file never exists for
  the timer task to enable. The timer task is now skipped in check mode when
  either package task would have newly installed. Real applies were unaffected
  (the package is actually installed first); found during the live rollout
  after 1.6.0.

## [1.6.0] - 2026-09-24

### Added

- `cloudflare_ssl`: `cloudflare_ssl_domains` requests names other than the inventory
  hostname (the first entry names the lineage), and `cloudflare_ssl_manage_renewal_timer`
  enables the packaged certbot renewal timer.
- `cockpit`: `cockpit_allowed_cidrs` opens TCP 9090 through firewalld with one rich rule
  per CIDR, empty by default; `cockpit_service_name`, `cockpit_cert_owner`,
  `cockpit_cert_group` and `cockpit_cert_mode`; `cockpit_remove_blanket_firewalld_service`
  disables the zone-wide `cockpit` firewalld service once `cockpit_allowed_cidrs` is set;
  `cockpit_firewalld_zone` (str, default `""` = the host's default zone) targets the rich
  rules and blanket-service removal at a specific zone, since a host whose interfaces are
  bound to a non-default zone otherwise gets rich rules in an unused zone while the real
  zone-wide allow survives.
- First molecule scenarios for both roles.

### Fixed

- `cloudflare_ssl`: install the `certbot` CLI package, which ships
  `certbot-renew.timer`. With only `python3-certbot` installed there was no timer, so
  certificates were issued once and never renewed — srv01's Cockpit certificate expired
  on 2026-08-02 as a result.
- `cockpit`: renewals are delivered by a `renewal-hooks/deploy` hook guarded on
  `RENEWED_LINEAGE` instead of a `renewal-hooks/post` hook that ran after every attempt;
  the legacy hook is removed. The role manages `cockpit.socket` instead of the static
  `cockpit.service`, and sets certificate ownership through variables rather than a
  Debian-only chown task.

## [1.5.0] - 2026-09-13

### Added

- `mikrotik_backup` role: nightly SFTP pull of on-device MikroTik RouterOS backup and
  export files, with Uptime Kuma monitoring.
- `libvirt_usb_reattach` role: udev rule per USB device (matched by serial) starts a
  oneshot unit that live detach/attaches the device to its libvirt domain when the
  domain's bus/device binding has gone stale after a replug or reset.
- `restic_backup`: `restic_backup_btrfs_snapshot_subvolumes` backs up from read-only
  btrfs snapshots mounted over the original paths in a private mount namespace.
- `restic_backup`: `restic_backup_skip_when_unreachable` exits 0 without a Kuma ping
  when the NAS cannot be reached, for roaming hosts.
- `restic_backup`: `restic_backup_require_ac_power` and `restic_backup_keep_hourly`.

### Fixed

- `restic_backup`: prune and check run at most once per day on the prune weekday, so
  hosts with more than one run a day no longer prune repeatedly.
- `restic_backup`: check mode on a host without the units no longer fails at the timer task.

## [1.4.0] - 2026-09-12

### Added

- `restic_backup` role: nightly restic backups of application data to an SFTP
  repository with Postgres, MariaDB and SQLite dumps, retention, weekly prune and
  integrity check, and an optional Uptime Kuma push ping. Initialises the repository
  on first run; the backup service never does, so a deleted repository fails loudly.

## [1.1.0] - 2026-05-28

### Changed

- Relicensed from GPL-2.0-or-later to MIT.
- Added `meta/argument_specs.yml` and regenerated role + collection READMEs to the
  standardized house style.
- Idempotency hardening across the roles.

### Known issues

- The collection lints under the `basic` profile. `raspberry_pi_network_toolkit`
  still carries `var-naming[no-role-prefix]` warnings; its production-profile
  cleanup is deferred (see `.ansible-lint`).

## [1.0.0] - 2026-05-01

### Added

- Initial release of `danmwallace.linux`.
- Roles migrated from the legacy `ansible-homelab-roles` repo:
  - `cloudflare_ssl` (formerly `ansible_ssl_cloudflare`) — issue/renew TLS certs via Cloudflare DNS challenge.
  - `cockpit` (formerly `ansible_common_cockpit`) — install and configure the Cockpit web admin UI.
  - `restic_restore` (formerly `ansible_restic_restore`) — restore data from a Restic repository.
  - `raspberry_pi_network_toolkit` — Raspberry Pi network diagnostic + service tooling.
