"""PostgreSQL persistence for normalized job records.

The collector remains usable with JSON only. PostgreSQL is enabled explicitly
with ``--postgres-url`` or the ``DATABASE_URL`` environment variable.
"""

from typing import Iterable, Mapping


def upsert_jobs(database_url: str, jobs: Iterable[Mapping]) -> int:
    """Upsert jobs and return the number of records written.

    psycopg is imported lazily so the existing JSON-only workflow does not
    require a database driver.
    """
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL output requires psycopg. Install dependencies with "
            "`pip install -r requirements.txt`."
        ) from exc

    records = list(jobs)
    if not records:
        return 0

    query = """
        INSERT INTO jobs (
            external_id, title, company, location, description, url, posted_at,
            source, collected_at, market, tags, raw
        )
        VALUES (
            %(external_id)s, %(title)s, %(company)s, %(location)s,
            %(description)s, %(url)s, %(posted_at)s, %(source)s,
            %(collected_at)s, %(market)s, %(tags)s, %(raw)s::jsonb
        )
        ON CONFLICT (source, external_id) DO UPDATE SET
            title = EXCLUDED.title,
            company = EXCLUDED.company,
            location = EXCLUDED.location,
            description = EXCLUDED.description,
            url = EXCLUDED.url,
            posted_at = EXCLUDED.posted_at,
            collected_at = EXCLUDED.collected_at,
            market = EXCLUDED.market,
            tags = EXCLUDED.tags,
            raw = EXCLUDED.raw
    """

    import json

    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            for job in records:
                cursor.execute(
                    query,
                    {
                        "external_id": str(job.get("id") or job.get("url") or job["title"]),
                        "title": job["title"],
                        "company": job["company"],
                        "location": job["location"],
                        "description": job.get("description", ""),
                        "url": job.get("url", ""),
                        "posted_at": job.get("posted_at") or None,
                        "source": job.get("source") or "unknown",
                        "collected_at": job.get("scraped_at") or None,
                        "market": job.get("market") or "Unknown",
                        "tags": job.get("tags") or [],
                        "raw": json.dumps(dict(job), ensure_ascii=False),
                    },
                )
    return len(records)
