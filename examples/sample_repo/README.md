# Sample Repo

A tiny example codebase used to demo Cascade.

## Structure

```
sample_repo/
├── auth.py    JWT-style session authentication
├── db.py      SQLite connection + helpers
└── README.md  this file
```

## Try Cascade against it

From the project root:

```bash
cascade ask "How does authentication work in this codebase?" -w examples/sample_repo
cascade ask "Where are database connections managed?" -w examples/sample_repo
cascade ask "Is there an audit log? If so, what does it record?" -w examples/sample_repo
```
