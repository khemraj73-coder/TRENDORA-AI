# Backup and Recovery

## SQLite

Stop writers and copy `trendora.sqlite3`:

```sh
cp trendora.sqlite3 "trendora-$(date +%Y%m%d-%H%M%S).sqlite3"
```

Restore it after stopping the application, then run `alembic -c backend/alembic.ini upgrade head`.

## PostgreSQL

Use provider-managed snapshots or `pg_dump`:

```sh
pg_dump "$DATABASE_URL" --format=custom --file=trendora.dump
pg_restore --clean --if-exists --dbname="$DATABASE_URL" trendora.dump
```

Test restored copies before production recovery. Back up generated media and object storage separately.
