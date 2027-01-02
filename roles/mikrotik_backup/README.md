# danmwallace.linux.mikrotik_backup

Pulls nightly backup files from [MikroTik RouterOS](https://mikrotik.com/software)
devices over SFTP, using a dedicated SSH identity and pinned host keys. The role
only **collects**: an on-device scheduler must already write
`<identity>-<YYYYMMDD>.backup` (encrypted binary backup) and
`<identity>-<YYYYMMDD>.rsc` (`/export`) into a directory on the device, such as
`disk1/backups` on a USB disk. A generated script
(`/usr/local/libexec/mikrotik-backup/run`), driven by a systemd timer, fetches
**today's** pair from each device into `/var/lib/mikrotik-backup/<name>/`
(directories `0700`, files `0600`) and prunes old local copies.

With `mikrotik_backup_drift_check: true`, each night's `.rsc` is also
compared with the previous night's and the result goes to a second Kuma push
monitor, so a configuration change nobody meant to make shows up the next
morning; see [Config drift check](#config-drift-check).

Files land in a local directory that is meant to be picked up by
[`danmwallace.linux.restic_backup`](../restic_backup/README.md), which ships
them to the NAS with snapshot history. A device failure never stops the other
devices from being pulled, but it does skip the Uptime Kuma push and makes the
service exit non-zero.

## Requirements

- Ansible >= 2.16
- A Fedora (or other RHEL-family) target with systemd; the role installs
  `openssh-clients` via the `package` module. On an image-based host (bootc,
  rpm-ostree) it installs nothing (`mikrotik_backup_install_packages`
  defaults to `false` there) and the **OS image must provide** `sftp` and
  `ssh`; see [Notes](#notes).
- SSH reachability from the target to each device (firewall and
  `/ip service set ssh address=...` must allow it)
- On each RouterOS device, a read-only backup account that authorises this
  host's public key — see [Device bootstrap](#device-bootstrap)
- An on-device script and scheduler that write the backup pair before the
  pull runs (default 00:30 device time, pull at 01:15 device time)

## Role Variables

| Variable | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `mikrotik_backup_devices` | list of dict | yes | `[]` | RouterOS devices to pull from. Each entry: `name` (local subdirectory and SSH alias suffix `mikrotik-backup-<name>`, required), `host` (hostname or IP, required), `host_key` (pinned host key as `"<type> <base64>"` without a hostname, required), `identity` (file prefix written by the device job, required), `user` (optional, falls back to `mikrotik_backup_default_user`), `port` (optional, falls back to `mikrotik_backup_default_port`), `remote_dir` (optional, falls back to `mikrotik_backup_default_remote_dir`). `name` and `identity` may only contain letters, digits, `.`, `_` and `-`. |
| `mikrotik_backup_default_user` | str | no | `backup` | Device user for entries without a `user` key. |
| `mikrotik_backup_default_port` | int | no | `22` | SSH port for entries without a `port` key. |
| `mikrotik_backup_default_remote_dir` | str | no | `disk1/backups` | Remote directory for entries without a `remote_dir` key. Relative to the RouterOS file root. |
| `mikrotik_backup_dir` | str | no | `/var/lib/mikrotik-backup` | Local directory receiving one subdirectory per device. Add it to `restic_backup_paths`. |
| `mikrotik_backup_retention_days` | int | no | `14` | Local copies older than this many days are deleted, per device, after that device's pull succeeds. |
| `mikrotik_backup_allow_previous_day` | bool | no | `false` | When today's pair is missing or incomplete, accept yesterday's pair instead of failing the device. |
| `mikrotik_backup_install_packages` | bool | no | `false` on image-based hosts (`ansible_facts.pkg_mgr == 'atomic_container'`), else `true` | Install `openssh-clients` with the `package` module. When `false`, the role only checks that `sftp` and `ssh` are on the `PATH` and fails naming any that are missing. |
| `mikrotik_backup_ssh_key_path` | str | no | `/etc/mikrotik-backup/id_ed25519` | Private key path for the dedicated SSH identity. The public key is written next to it with a `.pub` suffix. |
| `mikrotik_backup_verify_connectivity` | bool | no | `true` | During the role run, open an SFTP session to every device and fail with the public key to authorise if any cannot be reached. |
| `mikrotik_backup_device_timezone` | str | no | `America/New_York` | IANA timezone the devices stamp file names in. "Today" is computed in this zone, so a UTC host still fetches the right pair. Must exist under `/usr/share/zoneinfo`. |
| `mikrotik_backup_schedule` | str | no | `"*-*-* 01:15:00 America/New_York"` | systemd `OnCalendar` expression for the timer. Keep the trailing timezone so the pull stays after the device job across DST. |
| `mikrotik_backup_randomized_delay` | str | no | `5m` | systemd `RandomizedDelaySec` for the timer. |
| `mikrotik_backup_kuma_push_url` | str | no | `""` | Uptime Kuma push URL, without a query string. Pinged only after every device succeeded. Empty disables it. **Supply from vault.** |
| `mikrotik_backup_drift_check` | bool | no | `false` | After the pull, compare each pulled device's `.rsc` with the previous day's and report drift. See [Config drift check](#config-drift-check). |
| `mikrotik_backup_drift_ignore` | list | no | `[]` | Extended regexes (awk syntax). Export lines matching one are left out of the drift comparison. See [Config drift check](#config-drift-check). |
| `mikrotik_backup_drift_kuma_push_url` | str | no | `""` | Uptime Kuma push URL, without a query string, for the drift check. A **separate** monitor from `mikrotik_backup_kuma_push_url`. Pushed on every run while the check is on. Empty skips the push (the journal and diff files still get the result). **Supply from vault.** |

## Dependencies

None declared in `meta/main.yml`. In practice the pulled directory is only
off-host once `danmwallace.linux.restic_backup` backs it up; the two roles are
independent and ordered by their timers.

## Example Playbook

```yaml
- hosts: util01
  become: true
  roles:
    - role: danmwallace.linux.mikrotik_backup
    - role: danmwallace.linux.restic_backup
```

With `host_vars/util01.yml`:

```yaml
mikrotik_backup_devices:
  - name: home-01
    host: 10.10.99.1
    host_key: "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI..."
    identity: home-01
  - name: home-sw01
    host: 10.10.99.2
    host_key: "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQ..."
    identity: home-sw01
    remote_dir: backups  # no USB disk: the device job writes to flash
mikrotik_backup_kuma_push_url: "{{ vault_mikrotik_backup_kuma_push_url }}"

restic_backup_paths:
  - /var/lib/mikrotik-backup
```

## What the Role Does

1. Asserts `mikrotik_backup_devices` is non-empty, has unique names, uses only
   safe characters in `name`, `identity` and `remote_dir`, and that every
   `host_key` looks like `"<type> <base64>"`.
2. Installs `openssh-clients` (for `sftp`). With
   `mikrotik_backup_install_packages: false` (the default on image-based
   hosts) it installs nothing and instead fails unless `sftp` and `ssh` are on
   the `PATH`.
3. Creates `/etc/mikrotik-backup`, the key directory,
   `/usr/local/libexec/mikrotik-backup` and `mikrotik_backup_dir` (mode
   `0700`), then one `0700` subdirectory per device.
4. Generates a dedicated ed25519 SSH keypair at `mikrotik_backup_ssh_key_path`
   if it doesn't already exist.
5. Pins each device's host key into `/etc/mikrotik-backup/known_hosts` under
   the alias `mikrotik-backup-<name>`.
6. Writes one `Host mikrotik-backup-<name>` alias per device to
   `/etc/ssh/ssh_config.d/60-mikrotik-backup.conf`, binding the dedicated key
   with `IdentitiesOnly yes`, `BatchMode yes`, the pinned host key file and
   `StrictHostKeyChecking yes`.
7. Writes `/etc/mikrotik-backup/mikrotik-backup.env` (mode `0600`) with
   `MIKROTIK_BACKUP_KUMA_PUSH_URL` and `MIKROTIK_BACKUP_DRIFT_KUMA_PUSH_URL`.
8. Writes the pull script to `/usr/local/libexec/mikrotik-backup/run` (mode
   `0700`) — see [What the pull script does](#what-the-pull-script-does).
9. When `mikrotik_backup_verify_connectivity` is true, opens an SFTP session to
   every device and `cd`s into its remote directory (read-only, never changes
   anything). If any device fails, the role reads the public key and fails with
   the failing devices, their SSH error and the key to authorise.
10. Installs and enables `mikrotik-backup.service` (oneshot) and
    `mikrotik-backup.timer`, reloading systemd first via the `Reload systemd`
    handler.

### What the pull script does

1. Sets `umask 077` and takes an exclusive `flock` so overlapping runs bail out.
2. Reads today's date once (`date +%Y%m%d`, host local time) so every device is
   checked against the same day even if the run crosses midnight.
3. For each device, in order:
   1. Removes leftover `.partial` files.
   2. Runs one `sftp -b <batchfile>` session that requests
      `<remote_dir>/<identity>-<today>.backup` and `.rsc` by exact name into
      hidden `.partial` files.
   3. If the SSH session itself fails, logs the error and the public key path
      to authorise, and marks the device failed.
   4. If either file is missing or empty, logs which one, discards the partials
      and — only when `mikrotik_backup_allow_previous_day` is true — retries with
      yesterday's date. Otherwise the device is marked failed.
   5. On success, sets both files to `0600` and renames them into place
      atomically, then deletes that device's `*.backup` / `*.rsc` /
      `*.rsc.diff` copies older than `mikrotik_backup_retention_days`.
4. With `mikrotik_backup_drift_check: true`, compares each pulled device's
   `.rsc` with the previous day's and pushes the result to
   `MIKROTIK_BACKUP_DRIFT_KUMA_PUSH_URL` — even when another device failed;
   see [Config drift check](#config-drift-check).
5. If any device failed, logs `failed devices: ...` to stderr and exits `1`
   without pinging Uptime Kuma.
6. Otherwise, if `MIKROTIK_BACKUP_KUMA_PUSH_URL` is set, pings it with
   `?status=up&msg=OK`.

All output goes to the journal: `journalctl -u mikrotik-backup.service`.

## Config drift check

Off by default. With `mikrotik_backup_drift_check: true` and
`mikrotik_backup_drift_kuma_push_url` set, every run compares, for each device
it pulled, `<identity>-<stamp>.rsc` with `<identity>-<stamp - 1 day>.rsc` in
the same local directory (the stamp is the date of the pair it fetched, in
`mikrotik_backup_device_timezone`). It is read-only towards the devices: it
only diffs files the pull already brought home.

What counts as a change. Both exports are normalised first:

- The comment block before the first command is dropped. Its first line,
  `# 2026-12-24 00:30:00 by RouterOS 7.25.3`, changes every night; on
  home-01 and home-sw01 that was the **only** line that differed between
  quiet nights (checked over the 15 consecutive nights from 2026-12-07 to
  12-22). The rest of the block (`# software id`, `# model`,
  `# serial number`) describes the hardware.
- Commands are grouped by menu path (`/ip firewall filter`,
  `/system scheduler`) with a stable sort. The RouterOS 7.24.2 to 7.25.3
  upgrade rewrote the export in another section order: 244 raw changed lines
  on home-01, 6 after normalising (the configuration changes made that
  evening, plus two settings 7.25 newly exports). Entries keep their order
  inside a menu, because firewall rule order matters.
- Terse (`/export terse`) and default exports both work: continuation lines
  and bare `add` / `set` lines belong to the menu above them.
- Lines matching a pattern in `mikrotik_backup_drift_ignore` are dropped.
  RouterOS 7.25.3 on home-01 prints the default
  `/system gps set set-system-time=no` on some nights only (2 of 11 from
  2026-12-23 to 2027-01-02), which without an ignore gives a false down alert
  and a recovery each time; `'^/system gps '` silences it. Patterns are
  extended regexes matched against one export line as RouterOS wrote it
  (without the menu tag), so an entry continued over several lines is
  matched line by line. Keep them narrow: an ignored line is never reported,
  even when its value really changes.

The result:

| Situation | Push | Message (example) |
| --- | --- | --- |
| No device changed | `status=up` | `no config change` |
| A device changed | `status=down` | `config changed: home-01: 3 line(s) in /ip firewall filter, /ip service` |
| No export from the day before (first night, a gap) | `status=up` | `no config change; home-01: no export from 20261223 to compare` |
| A device's pull failed | `status=up` unless another changed | `no config change; home-sw01: not checked, pull failed` |

On a change, the unified diff (normalised, menu tags removed) goes to the
journal (`mikrotik-backup: <name>: drift: ...`, first 200 lines) and to
`<identity>-<stamp>.rsc.diff` (mode `0600`) next to the backups, where restic
picks it up. Diff files are pruned with the backups. The service's exit
status is unaffected: drift is reported, not failed.

**A deliberate change produces exactly one down alert.** Night N compares N
with N-1, sees the change and pushes down. Night N+1 compares N+1 with N,
sees nothing new and pushes up, so the monitor clears by itself. Nothing
needs acknowledging; read the diff, and if the change wasn't yours, act on
it. A RouterOS upgrade can trigger that one alert too, when the new version
exports a setting it didn't before or moves an entry within its menu.

Set up the Kuma side as its own **Push** monitor with a heartbeat interval a
little over a day (e.g. 26 h), so it also goes down if the pulls stop
running. Keep it separate from the freshness monitor
(`mikrotik_backup_kuma_push_url`): one says "the backups are current", the
other "the configuration changed".

The exports RouterOS writes by default hide secrets (`hide-sensitive`), so
the diff in the journal holds no passwords. If your device job exports with
`show-sensitive`, the journal (readable by `adm` / `wheel` members) would
get changed secrets too; leave the check off or change the export.

## Device bootstrap

On each RouterOS device (in safe mode), create a restricted backup account and
authorise the key this role generated. Read the public key on the target
(`cat /etc/mikrotik-backup/id_ed25519.pub`), then:

```routeros
/user group add name=backup policy=ssh,ftp,read,sensitive comment="mikrotik_backup SFTP pull"
/user add name=backup group=backup address=192.168.70.11/32 password=([:rndstr length=40 from="ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"])
/user ssh-keys add user=backup key="<contents of id_ed25519.pub>"
/ip service set ssh available-from=<existing>,192.168.70.11/32
```

`sensitive` is required: without it RouterOS answers `Permission denied` for
the `.backup` file over SFTP while the `.rsc` still downloads, so every pull
fails. See [Notes](#notes) for what it costs. The password is random and never
used: once the user has a key, RouterOS's default
`password-authentication=yes-if-no-key` refuses password logins over SSH.

Get the device's host key for `host_key` from a trusted network and strip the
hostname:

```bash
ssh-keyscan -t ed25519 10.10.99.1 2>/dev/null | cut -d' ' -f2,3
```

If the device only offers RSA (RouterOS's default host key type), use
`-t rsa`, or switch it with `/ip ssh set host-key-type=ed25519` before
collecting the key.

## Notes

- **Image-based hosts (bootc, rpm-ostree).** There `ansible_facts.pkg_mgr` is
  `atomic_container`, and the `package` module dispatches to
  `community.general.atomic_container`, which was removed in community.general
  13.0.0, so the install task would fail outright. Forcing
  `ansible_package_use: dnf5` doesn't help: `/usr` is read-only. So
  `mikrotik_backup_install_packages` defaults to `false` on those hosts and
  **the image must provide** `sftp` and `ssh` (package `openssh-clients`). The
  role fails early naming any that are missing. The default reads
  `ansible_facts.pkg_mgr`, so the play needs facts gathered (or set the
  variable explicitly).
- **Timezones and timer ordering.** Devices stamp files with their own local
  date (00:30 device time by default). This role computes "today" in
  `mikrotik_backup_device_timezone` and schedules the pull in that zone
  (01:15 plus up to `mikrotik_backup_randomized_delay`), so the host's timezone
  doesn't matter. Keep the device clocks on NTP. `restic_backup`'s schedule is
  evaluated in the *host's* timezone: on a UTC host its default `01:30` is the
  previous evening in the Americas, so restic ships the pulled files on its
  next run. Move restic's schedule after the pull if a same-night off-host
  copy matters.
- **Add the directory to restic.** Nothing leaves the host until
  `mikrotik_backup_dir` is in `restic_backup_paths`. Local retention is short
  on purpose; restic holds the history.
- **RouterOS SFTP behaviour.** Paths are relative to the RouterOS file root
  (`disk1/backups`, not `/disk1/backups`). Directory listings come back in no
  useful order, so the script never parses `ls`; it asks for exact filenames.
  The account needs the `ftp` policy for SFTP file access, which on RouterOS
  also allows writing and deleting files — the address restriction and key-only
  login are what keep that account contained.
- **Binary backups need `sensitive`.** RouterOS only serves `.backup` files to
  accounts whose group has the `sensitive` policy (checked on RouterOS 7.25.3).
  The same policy also lets the account read secrets in plain text from the
  SSH CLI (`/export show-sensitive`), including a backup encryption password
  stored on the device. So whoever holds this role's SSH key can obtain both
  the encrypted backups and, potentially, the password that opens them. Keep
  the key on a host you trust, keep the user key-only and address-restricted,
  and don't store the encryption password on the device if that matters more
  than the convenience.
- **Freshness is strict by default.** If the device job did not run today (USB
  unmounted, clock wrong), the device fails and Kuma goes red, even if older
  files exist. `mikrotik_backup_allow_previous_day: true` tolerates one missed
  night.
- **Pruning waits for success.** A device that keeps failing keeps its last
  local copies instead of aging them all out.
- **Removing a device** drops its SSH alias and pull, but its pinned entry in
  `/etc/mikrotik-backup/known_hosts` and its local directory stay until removed
  by hand.
- `mikrotik_backup_verify_connectivity: false` lets the role converge before a
  device is bootstrapped; the nightly run will fail (and log the key path) until
  it is.

## License

MIT
