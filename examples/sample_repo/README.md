# Sample repository

The session example in auth.py uses opaque tokens and an in-memory dictionary. The SQLite example is in db.py. These files are fixtures for repository questions. Keep them separate from real credentials and application accounts.

From the Cascade root, run `python scripts/local_demo.py`. For a provider-backed check, ask where session expiration is handled and verify the cited lines against auth.py.
