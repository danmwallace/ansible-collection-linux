# danmwallace.linux.restic_backup

Runs nightly [Restic](https://restic.net/) backups of application data to an
SFTP repository on a NAS, over a dedicated SSH identity. Before each backup,
it dumps Postgres and MariaDB containers (via `podman exec`) and SQLite
databases (via the online `.backup` command) into
`/var/lib/restic-backup/dumps`, so live data directories never need to be
copied directly. The backup itself, retention (`restic forget`), and a
weekly prune + integrity check run from a generated script
(`/usr/local/libexec/restic-backup/run`) driven by a systemd timer.

The role initialises the repository on first run (`restic init`, only when
`restic cat config` returns exit code 10 — "does not exist"). The backup
service itself never initialises a repository, so if the repository
disappears out from under it, the next run fails loudly instead of quietly
starting a fresh, empty one.

A set of opt-in variables adapt the role for a laptop that isn't always on
mains power or reachable to the NAS — see
[Laptops / roaming hosts](#laptops--roaming-hosts).

## Requirements

- Ansible >= 2.16
- `community.general` (installed by the collection's `dependencies`, used
  transitively) and `ansible.posix`
- A Podman host if `restic_backup_postgres_dumps` or
  `restic_backup_mariadb_dumps` are used (dumps run via `podman exec`)
- Network reachability to `restic_backup_nas_host` over SSH/SFTP, and an
  account already provisioned there — see [NAS bootstrap](#nas-bootstrap)
- `restic`, `sqlite` (if `restic_backup_sqlite_dbs` is used) and
  `btrfs-progs` (if `restic_backup_btrfs_snapshot_subvolumes` is used) are
  installed by the role itself (via the `package` module); no
  pre-installation needed. On an image-based host (bootc, rpm-ostree) the
  role installs nothing (`restic_backup_install_packages` defaults to
  `false` there) and the **OS image must provide** the binaries; see
  [Gotchas](#gotchas).

## Role Variables

| Variable | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `restic_backup_password` | str | yes | — | Repository encryption password. Letters and digits only. **Supply from vault.** |
| `restic_backup_nas_host` | str | yes | — | Hostname or IP of the SFTP server. |
| `restic_backup_nas_host_key` | str | yes | — | Pinned SSH host key of the SFTP server, as `"<type> <base64>"` without a hostname. |
| `restic_backup_nas_user` | str | no | `restic-{{ inventory_hostname }}` | Remote user this host authenticates as. |
| `restic_backup_nas_base_path` | str | no | `/mnt/ssd-mirror/backups/restic` | Remote directory containing one repository directory per host. |
| `restic_backup_repository` | str | no | `sftp:restic-backup-nas:{{ restic_backup_nas_base_path }}/{{ inventory_hostname }}` | restic repository URL. The host alias `restic-backup-nas` is defined by this role. |
| `restic_backup_ssh_key_path` | str | no | `/etc/restic-backup/id_ed25519` | Private key path for the dedicated SSH identity. The public key is written next to it with a `.pub` suffix. |
| `restic_backup_skip_when_unreachable` | bool | no | `false` | Probe the NAS over SFTP first (4 attempts, 15s apart); if still unreachable, log and exit 0 without a Kuma ping. For roaming hosts — see [Laptops / roaming hosts](#laptops--roaming-hosts). |
| `restic_backup_paths` | list of str | no | `[]` | Directories to back up. `/var/lib/restic-backup/dumps` is always added. |
| `restic_backup_excludes` | list of str | no | `[]` | restic exclude patterns, one per entry. |
| `restic_backup_postgres_dumps` | list of dict | no | `[]` | Postgres containers to dump with `pg_dumpall` before each backup. Each entry: `container` (Podman container name, required), `user` (Postgres superuser inside the container, required). |
| `restic_backup_mariadb_dumps` | list of dict | no | `[]` | MariaDB containers to dump with `mariadb-dump`. Each entry: `container` (Podman container name, required). The root password is read from `MARIADB_ROOT_PASSWORD` inside the container. |
| `restic_backup_sqlite_dbs` | list of str | no | `[]` | SQLite databases captured with the online `.backup` command. Plain paths must exist; entries containing `*` or `?` are expanded as shell globs at run time and may match nothing. |
| `restic_backup_sqlite_ignore` | list of str | no | `[]` | SQLite files the [SQLite guard](#sqlite-guard) does not report, as shell globs matched against the full path (`*` also matches `/`, so `/home/me/.cache/*` covers everything below it). For databases that are deliberately not backed up. |
| `restic_backup_btrfs_snapshot_subvolumes` | list of str | no | `[]` | btrfs subvolume mount points to snapshot read-only as `<subvolume>/.restic-backup-snapshot` before each run and back up from instead of the live subvolume. See [Laptops / roaming hosts](#laptops--roaming-hosts). |
| `restic_backup_keep_hourly` | int | no | `0` | Hourly snapshots kept by `restic forget`. `0` omits `--keep-hourly`. |
| `restic_backup_keep_daily` | int | no | `7` | Daily snapshots kept by `restic forget`. |
| `restic_backup_keep_weekly` | int | no | `4` | Weekly snapshots kept by `restic forget`. |
| `restic_backup_keep_monthly` | int | no | `6` | Monthly snapshots kept by `restic forget`. |
| `restic_backup_prune_weekday` | int | no | `7` | ISO weekday (1 Monday to 7 Sunday) on which `restic prune` and `restic check` run. |
| `restic_backup_prune_max_age_days` | int | no | `0` | Also run `restic prune` and `restic check` when the last prune is at least this many days old, whatever the weekday. For roaming hosts that can miss `restic_backup_prune_weekday`. A missing or unparseable stamp counts as overdue. `0` disables it. See [Laptops / roaming hosts](#laptops--roaming-hosts). |
| `restic_backup_check_subset` | str | no | `"5%"` | Value passed to `restic check --read-data-subset`. |
| `restic_backup_schedule` | str | no | `"*-*-* 01:30:00"` | systemd `OnCalendar` expression for the timer. |
| `restic_backup_randomized_delay` | str | no | `30m` | systemd `RandomizedDelaySec` for the timer. |
| `restic_backup_require_ac_power` | bool | no | `false` | Add `ConditionACPower=true` to the service so runs are skipped on battery. For laptops. |
| `restic_backup_kuma_push_url` | str | no | `""` | Uptime Kuma push URL, without a query string. Pinged only after a fully successful run: `status=up`, or `status=down` naming the files when the [SQLite guard](#sqlite-guard) finds a database that isn't backed up. Empty disables it. **Supply from vault.** |
| `restic_backup_timer_enabled` | bool | no | `true` | Enable and start the timer. `false` installs the units but leaves the timer disabled and stopped; see [Reinstalling a host](#reinstalling-a-host). |
| `restic_backup_install_packages` | bool | no | `false` on image-based hosts (`ansible_facts.pkg_mgr == 'atomic_container'`), else `true` | Install `restic` (and `sqlite` / `btrfs-progs` when used) with the `package` module. When `false`, the role only checks that `restic` (and `sqlite3` / `btrfs` when used) is on the `PATH` and fails naming the missing binary. |

Restore variables, read only by `tasks_from: restore` (see [Restoring](#restoring)):

| Variable | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `restic_backup_restore_snapshot` | str | yes | `""` | Snapshot ID (from `restic snapshots`) or `latest`. Empty fails before anything is touched. |
| `restic_backup_restore_path` | str | yes | `""` | Absolute path inside the snapshot whose **contents** are restored, e.g. `/home/dwallace`. |
| `restic_backup_restore_target` | str | no | the path | Absolute directory the contents land in. |
| `restic_backup_restore_includes` | list of str | no | `[]` | `restic --include` patterns, **relative to the path** (`/Notebook`, not `/home/dwallace/Notebook`). Empty restores everything under it. |
| `restic_backup_restore_owner` | str | no | `""` | `chown -R` the target to this user afterwards. Empty keeps the numeric owners restic restored (right when the UID is unchanged). |
| `restic_backup_restore_group` | str | no | the owner | Group for that `chown`. |

## Dependencies

None declared in `meta/main.yml`. The target host needs Podman if any
Postgres or MariaDB dumps are configured; there is no dependency on another
role to provide it.

## Example Playbook

```yaml
- hosts: app_servers
  become: true
  roles:
    - role: danmwallace.linux.restic_backup
      vars:
        restic_backup_password: "{{ vault_restic_backup_password }}"
        restic_backup_nas_host: nas.lan
        restic_backup_nas_host_key: "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI..."
        restic_backup_paths:
          - /opt/podman/wsb
        restic_backup_postgres_dumps:
          - container: wsb-db
            user: postgres
        restic_backup_sqlite_dbs:
          - /opt/podman/mini-maintenance/data/*.db
        restic_backup_kuma_push_url: "{{ vault_restic_backup_kuma_push_url }}"
```

## What the Role Does

1. Asserts `restic_backup_password`, `restic_backup_nas_host`,
   `restic_backup_nas_host_key` and `restic_backup_paths` are all set, and
   that the password is letters and digits only.
2. Installs `restic` (and `sqlite` if `restic_backup_sqlite_dbs` is
   non-empty, `btrfs-progs` if `restic_backup_btrfs_snapshot_subvolumes` is
   non-empty). With `restic_backup_install_packages: false` (the default on
   image-based hosts) it installs nothing and instead fails unless `restic`
   (and `sqlite3` / `btrfs` under the same conditions) is on the `PATH`.
3. Creates `/etc/restic-backup`, `/usr/local/libexec/restic-backup`,
   `/var/lib/restic-backup` and `/var/cache/restic-backup` (mode `0700`).
4. Generates a dedicated ed25519 SSH keypair at `restic_backup_ssh_key_path`
   (default `/etc/restic-backup/id_ed25519`) if it doesn't already exist.
5. Pins the NAS host key into `/etc/restic-backup/known_hosts` under the
   alias `restic-backup-nas`.
6. Writes the SSH alias `restic-backup-nas` to
   `/etc/ssh/ssh_config.d/60-restic-backup.conf`, binding the dedicated key,
   the pinned host key file, and strict host key checking.
7. Writes `/etc/restic-backup/restic-backup.env` (mode `0600`) with
   `RESTIC_REPOSITORY`, `RESTIC_PASSWORD`, `RESTIC_CACHE_DIR` and
   `RESTIC_BACKUP_KUMA_PUSH_URL`.
8. Writes `/etc/restic-backup/excludes.txt` from `restic_backup_excludes`
   plus `<subvolume>/.restic-backup-snapshot` for each entry in
   `restic_backup_btrfs_snapshot_subvolumes`.
9. Writes the backup script to `/usr/local/libexec/restic-backup/run`
   (mode `0700`) — see [What the backup script does](#what-the-backup-script-does).
10. Runs `restic cat config` to check whether the repository is reachable.
    If it fails with any exit code other than `0` (reachable) or `10`
    (repository does not exist), the role reads the host's public key and
    fails with a message telling you which key to authorise on the NAS.
11. If the repository does not exist (`restic cat config` exit code `10`),
    runs `restic init` to create it. This is the **only** place the
    repository is initialised — the backup script never does this.
12. Installs and enables the `restic-backup.service` (oneshot) and
    `restic-backup.timer` systemd units, reloading systemd first via the
    `Reload systemd` handler.

### What the backup script does

The generated `/usr/local/libexec/restic-backup/run` script (run by the
timer):

1. Takes an exclusive lock (`flock`) so overlapping runs bail out instead of
   racing.
2. If `restic_backup_btrfs_snapshot_subvolumes` is non-empty, deletes any
   snapshot left behind by a killed prior run — before the reachability
   probe below, so a stale snapshot doesn't sit around for the whole time
   the laptop is away from the NAS.
3. If `restic_backup_skip_when_unreachable` is set, probes the NAS with
   `sftp -b /dev/null -o ConnectTimeout=10 restic-backup-nas`, retrying up
   to 4 attempts 15 seconds apart (no sleep after the last); if every
   attempt fails it logs "NAS unreachable, skipping this run" and exits 0
   without pinging Kuma. The retries cover a run that fires right after
   resume from suspend, before Wi-Fi has reconnected — see
   [Laptops / roaming hosts](#laptops--roaming-hosts).
4. If `restic_backup_btrfs_snapshot_subvolumes` is non-empty: takes a fresh
   read-only snapshot of each subvolume at
   `<subvolume>/.restic-backup-snapshot`, then re-executes itself inside a
   private mount namespace (`RESTIC_BACKUP_IN_NAMESPACE=1 unshare --mount
   --propagation private "$(readlink -f "$0")"`) which refuses to proceed
   unless it is actually running inside a private mount namespace, then
   bind-mounts each snapshot back over its own subvolume before the run
   continues — restic reads the frozen snapshot but records the original
   path. An `EXIT` trap deletes the snapshots when the namespaced run ends
   (including on `TERM`/`INT`). See
   [Laptops / roaming hosts](#laptops--roaming-hosts).
5. Runs `restic unlock` to clear stale locks from a prior interrupted run.
6. Recreates `/var/lib/restic-backup/dumps` (and `dumps/sqlite`) from
   scratch.
7. Dumps each configured Postgres container with `pg_dumpall` and each
   MariaDB container with `mariadb-dump`, gzipped to
   `dumps/<container>.sql.gz`.
8. Backs up each configured SQLite database with `sqlite3 ... .backup`,
   writing to `dumps/sqlite/<name>`, where `<name>` is the database's
   absolute path with the leading `/` stripped and remaining `/` replaced
   with `_` (e.g. `/opt/podman/app/data.db` becomes
   `opt_podman_app_data.db`).
9. Runs `restic backup --one-file-system --tag nightly` over
   `restic_backup_paths` plus the dump directory, excluding
   `/etc/restic-backup/excludes.txt`.
10. Runs the [SQLite guard](#sqlite-guard): looks for SQLite databases
    under `restic_backup_paths` that the new snapshot lacks and no
    `restic_backup_sqlite_dbs` dump covers, and logs each one. It never
    fails the run.
11. Runs `restic forget` with the configured retention: `--keep-hourly` is
    included only when `restic_backup_keep_hourly` is greater than `0`, plus
    the daily/weekly/monthly counts.
12. On `restic_backup_prune_weekday` (ISO weekday, default `7` = Sunday),
    and at most once per calendar day — tracked in
    `/var/lib/restic-backup/last-prune` — also runs `restic prune` and
    `restic check --read-data-subset=<restic_backup_check_subset>`. This
    keeps a host that runs the timer more than once a day (e.g. every 4
    hours) from pruning and checking on every one of that day's runs. With
    `restic_backup_prune_max_age_days` above `0`, they also run on any other
    day once the stamp is at least that many days old, or missing or
    unparseable.
13. If `RESTIC_BACKUP_KUMA_PUSH_URL` is set, pings it — only after every
    prior step has succeeded, since the script runs under `set -euo
    pipefail`. Normally with `?status=up&msg=OK`; when the SQLite guard
    found uncovered databases, with `status=down` and a URL-encoded `msg`
    naming them.

A `Reload systemd` handler fires when the systemd unit files change, so a
new schedule or service definition takes effect without a manual
`daemon-reload`.

## SQLite guard

Hosts usually exclude live SQLite files (`**/*.db*`) and capture them
through `restic_backup_sqlite_dbs` instead, because a copy of a database
that is being written can be inconsistent. Nothing used to notice a
database that the excludes drop but no dump covers, so a new app's
database could silently never be backed up. After each backup the run now
checks for that:

1. `find` lists `*.db`, `*.sqlite` and `*.sqlite3` files under
   `restic_backup_paths` (with `-xdev`, like restic's
   `--one-file-system`). The dump directory is not scanned.
2. It drops files that this run dumped (compared by real path), files
   matching a `restic_backup_sqlite_ignore` glob, and files without the
   `SQLite format 3` header (a non-SQLite `.db` is not a database at risk).
   `-wal` and `-shm` files are part of their database and never reported
   on their own.
3. For what is left, it asks restic which of those paths the snapshot just
   written holds (`restic ls --tag nightly latest <files>`). A file the
   snapshot holds was backed up as a plain file and is fine. The answer
   comes from restic, so it follows the real exclude rules: patterns,
   excluded directories and `!` negations alike. Most nights nothing is
   left after step 2 and restic is not called at all.
4. Each file still missing (and still present on disk) is logged as
   `WARNING: SQLite database not backed up (excluded, no dump, not
   ignored): <path>`.

The run still exits 0, applies retention and prunes as usual. Only the
Kuma push changes: `status=down` with a message such as `2 SQLite file(s)
excluded without a dump: /opt/podman/app/data/app.db ...`, cut at about 200
characters with `... (see journal)`. The monitor goes red on the first run
with a gap and back to green on the first run without one. If the guard
cannot list the snapshot, the push is down with that reason.

To clear it, either add the database to `restic_backup_sqlite_dbs` (and
keep it excluded), or, if it is deliberately not backed up (a cache, a
container image layer), add a glob for it to `restic_backup_sqlite_ignore`:

```yaml
restic_backup_sqlite_ignore:
  - /home/dwallace/.cache/*
  - /home/dwallace/.local/share/containers/*
```

A database inside an excluded *directory* counts too: excluded is excluded.
On a workstation backing up a home directory, expect to list cache and
container storage directories once.

## NAS bootstrap

Before a host's first run, it needs an account and repository directory on
the TrueNAS SFTP server. That side is provisioned with
`tools/truenas-restic-bootstrap.py`, which lives in the control repo
(`ansible-homelab-cfg`), not in this collection. Run it from that repo:

```bash
tools/truenas-restic-bootstrap.py [--dry-run] host=/path/to/key.pub ...
```

It creates the `restic-<inventory_hostname>` user and that host's
repository directory under `restic_backup_nas_base_path`, authorising the
host's dedicated SSH public key — the file this role writes at
`restic_backup_ssh_key_path` + `.pub` (default
`/etc/restic-backup/id_ed25519.pub`). Run it (with `--dry-run` first to
preview) before the role's first run against a new host; if it hasn't been
run yet, step 10 above fails with the exact public key you need to
authorise.

## Restoring

`tasks_from: restore` restores the contents of one path in one snapshot into
a target directory, through the SSH alias and key the main tasks set up, so
the main tasks must have run on the host first (same variables):

```yaml
- hosts: frmwrk
  become: true
  tasks:
    - name: Restore the home directory from the pre-wipe snapshot
      ansible.builtin.include_role:
        name: danmwallace.linux.restic_backup
        tasks_from: restore
      vars:
        restic_backup_restore_snapshot: 4f2a91c0   # restic snapshots
        restic_backup_restore_path: /home/dwallace
```

It runs `restic restore <snapshot>:<path> --target <target>`, so
`/home/dwallace/Notebook` in the snapshot lands at
`<target>/Notebook`, not `<target>/home/dwallace/Notebook`. It skips the
`security.selinux` xattr and runs `restorecon -R` on the target afterwards,
so SELinux stays enforcing throughout and files get the labels their new
location should have. It fails when restic exits non-zero, and when the
restore matched no files at all: restic itself exits 0 then, which is how a
mistyped include (an absolute original path, say) would otherwise pass as
a successful empty restore. Files already identical in the target are
skipped, so a re-run after an interruption only fetches what is missing.

### Reinstalling a host

A reinstalled host gets a new SSH identity, and its backup timer must not
run before the restore: the first run would back up the near-empty new home
and make it `latest`. In order:

1. On the old install, run a last backup and note its ID:
   `systemctl start restic-backup.service`, then `restic snapshots` (as in
   the runbook below).
2. After the reinstall, apply the role with
   `restic_backup_timer_enabled: false`. It fails at the repository check
   and prints the new public key.
3. Authorise that key on the NAS ([NAS bootstrap](#nas-bootstrap)); the
   repository directory and its snapshots are untouched.
4. Re-apply with the timer still disabled, then `tasks_from: restore` with
   the snapshot ID from step 1.
5. Re-apply with `restic_backup_timer_enabled: true`.

Restore before anyone logs in to the desktop, so no application is writing
into the home directory while it is restored.

## Restore runbook

All of the following read `/etc/restic-backup/restic-backup.env` to export
`RESTIC_REPOSITORY` and `RESTIC_PASSWORD` (and the Kuma URL, harmlessly)
into the shell, so the `restic` CLI can talk to the repository directly:

```bash
sudo bash -c 'set -a; . /etc/restic-backup/restic-backup.env; set +a; restic snapshots'
sudo bash -c 'set -a; . /etc/restic-backup/restic-backup.env; set +a; restic restore latest --target /tmp/restore --include /opt/podman/<app>'
sudo bash -c 'set -a; . /etc/restic-backup/restic-backup.env; set +a; restic dump latest /var/lib/restic-backup/dumps/<container>.sql.gz' | gunzip | podman exec -i <container> psql -U <user> -d postgres
```

- The first command lists available snapshots.
- The second restores a specific path from the latest snapshot into
  `/tmp/restore`.
- The third restores a Postgres dump by streaming it straight into `psql`
  inside the target container — no restore-to-disk step needed. For a
  MariaDB dump, pipe the decompressed `.sql.gz` into `podman exec -i
  <container> mariadb -u<user> -p<password>` (or `mysql`) instead of
  `psql`.
- SQLite dumps live under `dumps/sqlite/<name>`; restore them with
  `restic dump latest /var/lib/restic-backup/dumps/sqlite/<name>` and
  overwrite the live database file (with the app stopped).

## Gotchas

- On an image-based host (bootc, rpm-ostree), `ansible_facts.pkg_mgr` is
  `atomic_container`, and the `package` module dispatches to the
  deprecated `community.general.atomic_container` module, which fails with
  "missing required arguments: backend, image". Forcing
  `ansible_package_use: dnf5` (or `dnf`) doesn't help: `/usr` is read-only
  and the dnf Python bindings aren't there. So `restic_backup_install_packages`
  defaults to `false` on those hosts and **the image must provide**
  `restic`, plus `sqlite3` (package `sqlite`) if `restic_backup_sqlite_dbs`
  is used and `btrfs` (package `btrfs-progs`) if
  `restic_backup_btrfs_snapshot_subvolumes` is used. The role fails early
  with a message naming any that are missing. The default reads
  `ansible_facts.pkg_mgr`, so the play needs facts gathered (or set the
  variable explicitly).
- `restic_backup_password` must be letters and digits only. It is written
  unquoted into a systemd `EnvironmentFile`
  (`/etc/restic-backup/restic-backup.env`); other characters (spaces,
  `#`, quotes) can break how systemd parses the file. The role fails at
  "Assert the restic password uses only letters and digits" otherwise; the
  task runs under `no_log`, so its name is the only explanation shown.
- Don't add SQLite paths or globs to `restic_backup_paths`. They're
  dumped separately into `dumps/sqlite/`, which is already covered by the
  dump directory that's always included in the backup. Excluding the live
  file and its `-wal` / `-shm` in `restic_backup_excludes` is usual, so the
  snapshot doesn't also hold a possibly inconsistent copy; the
  [SQLite guard](#sqlite-guard) reports an excluded database that has no
  dump. In `restic_backup_sqlite_dbs`, only
  entries containing `*` or `?` are treated as shell globs (expanded with
  `nullglob`, so they can silently match nothing); everything else —
  including a literal `[` — is a literal path, and the run fails if it
  doesn't exist.
- A missing or deleted repository is never silently recreated by the
  backup service. Only a role run re-initialises it (on `restic cat
  config` exit code `10`). This is deliberate: if the repository
  disappears, backups fail loudly instead of quietly starting over with an
  empty one.
- `restic_backup_kuma_push_url` must be the push URL **without** its query
  string — no `?status=up&msg=OK`. The run script appends that itself, and
  only after every step in the backup has succeeded.
- Weekday `7` (Sunday, ISO weekday) is the default
  `restic_backup_prune_weekday`, when `restic prune` and `restic check
  --read-data-subset=<restic_backup_check_subset>` run in addition to the
  nightly backup and `forget` — but only once on that day, even on a host
  whose timer runs more than once a day; the stamp file
  `/var/lib/restic-backup/last-prune` tracks the last date they ran.

## Laptops / roaming hosts

`restic_backup_require_ac_power`, `restic_backup_skip_when_unreachable` and
`restic_backup_btrfs_snapshot_subvolumes` exist for hosts that aren't always
on mains power and reachable to the NAS — a laptop, not a server. Together:

- `restic_backup_require_ac_power` adds `ConditionACPower=true` to the
  service, so systemd skips the run entirely on battery — not a failed run,
  but not silent either: systemd logs "…was skipped because of an unmet
  condition check (ConditionACPower=true)" to the journal instead of
  actually starting the service. A manual `systemctl start
  restic-backup.service` while on battery will appear to do nothing beyond
  that one journal line — no `ExecStart`, no output, exit status still
  reported as success.
- `restic_backup_skip_when_unreachable` probes the NAS over SFTP before
  doing anything else, retrying a few times to ride out a brief resume-from-
  suspend gap before Wi-Fi reconnects; if every attempt still fails, the run
  exits 0 with no Kuma ping.
  **The probe can't tell a NAS that's genuinely down from a
  misconfiguration** — a stale `restic_backup_nas_host_key`, or an SSH
  public key the NAS hasn't authorised — since both make the SFTP probe
  fail the same way, and both skip silently. After first setting up a
  roaming host, confirm a real backup actually completed (check the
  repository with `restic snapshots`, not just that the service ran) rather
  than trusting the absence of errors. Because these runs never ping Kuma,
  the push monitor's heartbeat is the only thing that will eventually
  surface an unreachable NAS — set it comfortably longer than the longest
  stretch the host is expected to be away from the NAS, or it will alert on
  every ordinary trip.
- `restic_backup_btrfs_snapshot_subvolumes` backs up from a read-only
  snapshot instead of the live subvolume, so a backup that runs while the
  laptop is in use reads a consistent point-in-time view. Each snapshot
  lives at `<subvolume>/.restic-backup-snapshot` only for the duration of
  the run and is always deleted afterwards (including a leftover one from a
  run that got killed, cleaned up at the start of the next run) — you
  should never see it during normal use, and the snapshot directory is
  automatically added to `restic_backup_excludes` so it can't be walked
  twice. **Nested btrfs subvolumes, and any other filesystem mounted below
  a snapshotted subvolume, appear as empty directories inside the
  snapshot** — btrfs snapshots don't descend into child subvolumes, and a
  bind/regular mount isn't part of the subvolume at all. A container
  runtime using btrfs storage under a snapshotted path (e.g. Podman's
  `btrfs` storage driver under `/home`) is a common way to hit this; back
  such paths up separately, or exclude and accept they aren't covered.
- `restic prune` and `restic check` only run when a backup happens on
  `restic_backup_prune_weekday`. A laptop that is asleep, on battery or away
  from the NAS every Sunday never prunes or checks, and nothing alerts:
  `forget` still drops snapshots, but their data stays in the repository.
  Set `restic_backup_prune_max_age_days` (e.g. `7`) so a run also prunes
  and checks once the last prune in `/var/lib/restic-backup/last-prune` is
  that many days old. The weekday rule still applies, and both share the
  once-a-day guard.
- The service's `TimeoutStartSec=4h` gives a slow link enough time for a
  normal nightly run, but a laptop's **first** backup of a large home
  directory over a home or remote connection can take much longer than
  that. Run the initial backup while the host is on the home LAN so it has
  a fast path to the NAS, rather than letting the first attempt run
  unattended somewhere slower and time out.

## License

MIT
