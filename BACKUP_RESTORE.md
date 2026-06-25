# Personal OS - Backup and Restore Documentation

This document describes the procedures for backing up and restoring database and cache/state storage in Personal OS.

---

## 1. PostgreSQL Database Backup & Restore

Personal OS uses a PostgreSQL database (equipped with the `pgvector` extension) to store permanent data, including tasks, goals, commitments, long-term memory records (with vector embeddings), and user preferences.

### 1.1 Backup Procedures (Logical Dump)

To back up the PostgreSQL database, use `pg_dump`. Since PostgreSQL runs in a Docker container named `personal_os_db` (or as defined in your environment), you can execute the dump command from the host machine:

#### Command (Standard Docker environment):
```bash
# Generate a compressed custom-format archive backup
docker exec -t personal_os_db pg_dump -U postgres -F c -b -v -f /tmp/personal_os_backup.dump

# Copy the backup file from the container to the host machine
docker cp personal_os_db:/tmp/personal_os_backup.dump ./personal_os_backup.dump
```

#### Command (Local PostgreSQL installation):
```bash
# Run pg_dump directly on the host (replace credentials/host/port as needed)
pg_dump -h localhost -p 5432 -U postgres -F c -b -v -f personal_os_backup.dump personal_os
```

---

### 1.2 Restore Procedures

To restore the PostgreSQL database from a backup, use `pg_restore`. 

> [!WARNING]
> Restoring a database will overwrite existing tables and data. Ensure you have terminated active connections to the database before restoring.

#### Command (Standard Docker environment):
```bash
# Copy the backup file from the host machine into the container
docker cp ./personal_os_backup.dump personal_os_db:/tmp/personal_os_backup.dump

# Terminate active connections and drop/re-create the target database to ensure a clean restore
docker exec -it personal_os_db psql -U postgres -c "REVOKE CONNECT ON DATABASE postgres FROM public;"
docker exec -it personal_os_db psql -U postgres -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'postgres' AND pid <> pg_backend_pid();"
docker exec -it personal_os_db psql -U postgres -c "DROP DATABASE IF EXISTS postgres;"
docker exec -it personal_os_db psql -U postgres -c "CREATE DATABASE postgres;"

# Restore the backup (includes metadata and schemas)
docker exec -it personal_os_db pg_restore -U postgres -d postgres -v /tmp/personal_os_backup.dump
```

#### Command (Local PostgreSQL installation):
```bash
# Re-create database and run pg_restore on the host
dropdb -h localhost -p 5432 -U postgres postgres
createdb -h localhost -p 5432 -U postgres postgres
pg_restore -h localhost -p 5432 -U postgres -d postgres -v personal_os_backup.dump
```

---

## 2. Redis State Storage Backup & Restore

Personal OS uses Redis for short-term memory caching, event synchronization, and UI context snapshots. By default, Redis is configured with snapshotting (RDB) enabled.

### 2.1 Backup Procedures

#### Method A: Triggering an Instant Snapshot (Recommended)
You can force Redis to write its current state to the persistent RDB file on disk using the `BGSAVE` command:

```bash
# Trigger background save
docker exec -it personal_os_redis redis-cli BGSAVE

# Verify the save completed by checking the Redis logs or the last save timestamp
docker exec -it personal_os_redis redis-cli LASTSAVE
```

#### Method B: Copying the RDB File
Once saved, locate the `dump.rdb` file. If using the default docker-compose setup with a volume, copy it from the container:

```bash
# Copy the database dump file to the host
docker cp personal_os_redis:/data/dump.rdb ./redis_dump.rdb
```

---

### 2.2 Restore Procedures

To restore the Redis state:

1. Stop the running Redis service/container.
2. Copy the backup `redis_dump.rdb` back into the Redis data directory as `dump.rdb`.
3. Start the Redis service/container.

#### Commands (Docker environment):
```bash
# Stop the Redis container
docker stop personal_os_redis

# Copy the backup file into the Redis volume directory as dump.rdb
# Note: Adjust host source and container target paths as needed
docker run --rm -v personal-os_redis_data:/data -v %cd%:/backup alpine cp /backup/redis_dump.rdb /data/dump.rdb

# Restart the Redis container
docker start personal_os_redis
```

---

## 3. Disastrous Recovery & Migration Verification

To run a verification after a restore:
1. Access the health endpoint: `curl http://localhost:8000/health` (should return `"status": "healthy"`).
2. Check the `/metrics` endpoint: `curl http://localhost:8000/metrics` to ensure tasks and goals counts match expectations.
