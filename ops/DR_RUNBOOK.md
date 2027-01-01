# Disaster Recovery Runbook (Q20) — backup, restore, drill, retention

> The details behind `backend/gateway/backup.py`. For the short version, and for what to do
> when an e-mail arrives, see [README.md](README.md).

**Objectives**

| | One host for one organisation (the product today) | Decision Q20 for the frozen attorney side |
|---|---|---|
| RPO (how much is lost) | **one day**: the audit rows since last night | < 5 min; needs streaming replication, not built |
| RTO (how long it takes) | **under an hour**; rehearsed in 5 s with a year of rows, without installing Docker and the model | < 1 h |
| Kept | the newest `BACKUP_RETENTION_KEEP` sets (168) | 7 years off site |

The caretaker (`backend/gateway/caretaker.py`) makes a set every night, restores it into a
throwaway folder and reads it back. If that fails, or the newest good set is older than 26 hours,
it writes an e-mail.

---

## 0. What is backed up

`backend/gateway/backup.py` snapshots every **stateful** store into a
timestamped backup set under `BACKUP_DIR`:

| Store | Path (config) | Method |
|---|---|---|
| Audit log | `AUDIT_DB_PATH` | SQLite **online backup API** (tear-free, consistent) |
| Redaction mapping (reversible PII) | `MAPPING_DB_PATH` | SQLite online backup |
| Patent index (if materialised) | `PATENT_DB_PATH` | SQLite online backup (skipped if absent) |
| WORM audit archive | `AUDIT_ARCHIVE_DIR` | file-by-file copy of sealed segments |
| Audit rows not yet written | `AUDIT_OUTBOX_PATH` | file copy, taken before the audit log |
| Accounts (password hashes, never passwords) | `ACCOUNTS_DB_PATH` | SQLite online backup |
| Case list, security levels, masking dictionaries | `CASE_SUMMARY_DB_PATH`, `CASE_REGISTRY_PATH`, `TENANT_DICTS_DIR` | SQLite online backup / file copy |

Each set writes a `manifest.json` recording per-file `path` / `size` / `sha256`
plus `backup_id`, `created_at`, `schema_version`. The sha256 is the integrity
anchor: restore re-hashes every file and refuses a corrupted/tampered set.

**Not in a backup: the keys** (`MAPPING_ENCRYPTION_KEY`, `AUDIT_HMAC_KEY`,
`JWT_SECRET` in `.env`). Keep them somewhere else, apart from the backups. Without
the first, a restored masking map has every row and gives back no name; without the
second, no audit row can be verified. `BACKUP_DIR` should be on another disk.

> The AI Engine holds **no business state** (invariant #2) — only RAG vectors,
> which in the POC are in-memory and re-seeded on boot. Nothing on the AI Engine
> needs backing up.

---

## 1. Take a backup

```bash
# Single snapshot (no pruning).
python -m backend.gateway.backup snapshot

# Snapshot then sweep — keep only the N most-recent sets (retention).
python -m backend.gateway.backup snapshot --keep 168    # 168 nights

# List existing backup sets (oldest → newest).
python -m backend.gateway.backup list
```

Nightly, without containers: let cron or Task Scheduler run
`python -m backend.gateway.caretaker --once` every five minutes. It backs up at `BACKUP_HOUR`
(2 o'clock, Taipei) and does the watching as well.

---

## 2. Retention pruning

```bash
python -m backend.gateway.backup prune 168   # keep 168 newest, delete the rest
```

* Keeps the `N` lexically-newest sets (backup_id is a sortable timestamp).
* `prune 0` deletes **all** sets (explicit operator action only — a bare
  `snapshot` never prunes, and `snapshot --keep 0` is a deliberate no-op so a
  snapshot can never self-delete).
* A delete failure on one set (e.g. a Windows file lock) is recorded under
  `errors[]` and does **not** abort the others — pruning is best-effort sweeping.

---

## 3. Restore (integrity-verified)

```bash
python -m backend.gateway.backup restore <backup_id> /path/to/restore_target
```

Every file is copied into the target **under the name the service opens** (the set
calls the masking map `mapping.db`, the service `redaction_mapping.db`; `restored`
lists the names), **re-hashed**, and compared to the
manifest. The result reports `ok` (True only when every file present + hash
matched) and any `anomalies` (`sha256_mismatch` = bit-rot/tamper,
`missing_backup_file`). **Never** promote a restore with `ok=false` to primary;
the command exits 1.

Restoring over a data folder that a crashed instance left behind is safe:
`restore` deletes stale SQLite `-wal` / `-shm` / `-journal` files next to each
restored `.db` (listed in `removed_journals`). Otherwise SQLite would replay
them over the restored file on the next open — the audit db runs in WAL mode —
silently undoing the restore. Always stop the service first; a running
instance recreates them.

Cut-over (POC: stop service, swap files, restart):

```bash
systemctl stop patentmind-gateway
python -m backend.gateway.backup restore 20260610T090000 /opt/patentmind/data
systemctl start patentmind-gateway
# Verify the restored audit chain is intact (see §4) before accepting traffic.
```

---

## 4. Can it be restored?

```bash
python -m backend.gateway.backup prove              # the newest set
python -m backend.gateway.backup prove <backup_id>  # one that came back from another disk
python -m backend.gateway.backup drill              # make a set and prove it
```

The caretaker does this every night. It proves three independent things:

1. **Bytes**: every restored file has the sha256 of the manifest.
2. **Audit chain**: the restored `audit.db` is walked with `verify_global_chain`;
   `chain_intact` is true only when **zero** rows are broken.
3. **Masking map**: every row is decrypted with the key in use (`mapping`: `rows` /
   `unreadable`). The right files with the wrong key fail here.

`ok` means all three. With `ok: false`, look at `anomalies` and `chain` first; the older sets
are still there.

Before each new set the caretaker also asks whether the last audit row of the previous one is
still in the live trail. The hash chain shows a row that was changed or taken out of the middle;
when the newest rows are cut off, what is left is a valid chain, and only the backup remembers
them. What this does not show: rows written and cut off between two nights, and somebody who can
write to the backup disk as well. For those the audit archive has to leave the building
(`ARCHIVE_BACKEND=s3` with Object Lock).

A full rehearsal, with the services running before and after and the first computer deleted in
between: `python scripts/rehearse.py disk`. The last one is kept in
`docs/evaluation/rehearsal_disk_2027-01-01.json`.

---

## 5. GDPR / 個資法 right-to-erasure

```bash
python -m backend.gateway.backup erase <tenant_id> --dry-run   # preview
python -m backend.gateway.backup erase <tenant_id>             # commit
```

* **Erased:** the subject's reversible PII in the masking mapping table
  (`MAPPING_DB_PATH`). Deleting those rows makes the placeholders permanently
  un-reversible — the PII is gone.
* **Retained:** audit rows are **not** deleted (GDPR Art. 17(3) legal-hold /
  legal-claim exception). They store only hashes + a `user_id` label — no raw
  PII — so retention is compliant. (The audit table is also append-only at the
  DB level: erasure *must* live in the mutable mapping store by design.)
* Always `--dry-run` first; the receipt reports `would_erase_mapping_entries`
  and `audit_rows_retained`.

Somebody with an account on a host: `python -m backend.gateway.accounts remove <name>` deletes
name, address, password hash and cases, and signs them out everywhere. The account name stays,
and stays taken, because the audit trail speaks of it. Older backups still hold the rest until
they are swept (`BACKUP_RETENTION_KEEP` nights).

---

## 6. What is still missing

1. **Losing less than a day** needs streaming replication (Postgres WAL shipping, or litestream
   while the stores are SQLite). Decision Q20 asks for it on the attorney side.
2. **Another building.** The backups are on another disk of the same computer. Copy
   `BACKUP_HOST_DIR` somewhere else; for the WORM audit archive there is `ARCHIVE_BACKEND=s3`.
3. **Encryption of the backups.** Names in the masking map are encrypted with
   `MAPPING_ENCRYPTION_KEY`; the audit log holds hashes, user ids and case numbers in the clear.
   Never keep the key in the backup folder.
4. **A rehearsal on the real host.** In containers it was done once, on Docker Desktop
   (2027-01-01): backup, `docker compose down -v`, restore in 3 s, everything up in 22 s, the
   same people sign in. The model was a stand-in.
