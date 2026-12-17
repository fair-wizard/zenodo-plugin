# Zenodo Submission Plugin

Submit generated documents, and the machine-actionable DMP (maDMP) that goes with them, to
[Zenodo](https://zenodo.org) as a private draft.

Plugin UUID: `896a8be2-67c3-4984-8e29-0925f45f5bf2`

For FAIR Wizard and Data Stewardship Wizard 5.0 or newer.

## Parts

- `plugin/`: the UI. A **Submit to Zenodo** document action, a **Submissions** project tab,
  plugin settings and user settings (Zenodo accounts).
- `service/`: a FastAPI app holding the Zenodo connections and the upload history, meant to be
  mounted in [Engine Gateway](https://github.com/ds-wizard/engine-gateway).
- `database/`: PostgreSQL scripts.

## How it works

The browser sends the user's Wizard token and API URL to the service, which acts in the Wizard as
that user: it reads the project, documents and plugin settings, generates a missing maDMP and
downloads files. The token is not stored.

An upload is a series of short steps (create draft, community, metadata, one file each) recorded
in the database. The open page drives them, so closing the dialog does not stop an upload; after a
reload it is resumed from the dialog. A new draft carries the keyword `wizard-submission:<id>`, by
which it is found again if Zenodo's answer to its creation is lost.

When updating a draft, the plugin replaces only files that are unchanged since it uploaded them,
and changes metadata only if none of it was edited in Zenodo. It never publishes.

A document already submitted to the same Zenodo gets a new draft only when the user asks for a
separate submission; otherwise the dialog shows the existing one, also when it was submitted from
another tab meanwhile. Discarding an unfinished upload first shows what happens in Zenodo, and
deletes the draft only if the plugin created it and it holds nothing but the plugin's files.

The maDMP must be a JSON file. Nothing in the Wizard says what a format produces, so the settings
cannot offer only JSON formats: the service refuses an maDMP whose file is not JSON, before
anything is sent to Zenodo.

## Setup

### Database

```bash
# apply the scripts not applied yet, in order
psql "$DATABASE_URL" -f database/001_create_tables.sql
psql "$DATABASE_URL" -f database/002_add_write_baseline_and_lock_owner.sql
psql "$DATABASE_URL" -f database/003_link_to_wizard_tables.sql
```

In production the tables belong in the Wizard's own database. Run the scripts there as the owner of
the Wizard's tables, and give the service a role of its own (see [Database user](#database-user)).
The third script then links the records to the Wizard's:

| Deleted in the Wizard | Zenodo connections | Submission history |
| --------------------- | ------------------ | ------------------ |
| Organization | deleted | deleted |
| Project or document | kept | deleted |
| User | deleted | kept, without the person |

Nothing in Zenodo is touched. One deployment then serves one Wizard database, so
`ALLOWED_API_URLS` lists only instances that use it.

On a database of its own, such as for local development, the service works the same, but nothing is
deleted along with the Wizard's data.

### Database user

The service needs privileges on its own tables only:

| Table | Privileges | What for |
| ----- | ---------- | -------- |
| `p_896a8be2_connections` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | Users' Zenodo connections: stored on sign-in, renewed, removed on disconnect. |
| `p_896a8be2_oauth_states` | `SELECT`, `INSERT`, `DELETE` | Sign-ins in progress. |
| `p_896a8be2_submissions` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | Upload attempts and their history. |

```sql
GRANT SELECT, INSERT, UPDATE, DELETE
    ON p_896a8be2_connections, p_896a8be2_submissions TO <role>;
GRANT SELECT, INSERT, DELETE ON p_896a8be2_oauth_states TO <role>;
```

The service reads and writes no Wizard table: it gets what it needs through the Wizard's API, as the
signed-in user. The Wizard's tables are only the targets of foreign keys:

| Wizard table | Referenced by | When a row is deleted |
| ------------ | ------------- | --------------------- |
| `tenant` | all three tables | The organization's records are deleted. |
| `user_entity` | all three tables | Connections and sign-ins are deleted; history is kept without the person. |
| `project` | `p_896a8be2_submissions` | The project's history is deleted. |
| `document` | `p_896a8be2_submissions` | The document's history is deleted. |

Notes:

* Besides the table privileges, the role needs `LOGIN`, `CONNECT` on the database and `USAGE` on
  the schema (no `CREATE`, no ownership).
* The role needs no privileges on the Wizard's tables: PostgreSQL runs the foreign key checks and the
  `ON DELETE` actions as the table owners.
* No `USAGE` on sequences is needed, and do not grant `ALL`.
* A Wizard migration that recreates one of the tables above drops or is blocked by its foreign keys;
  the keys then have to be added again.

### Zenodo applications

Register an OAuth application at both
[Sandbox](https://sandbox.zenodo.org/account/settings/applications/) and
[Zenodo](https://zenodo.org/account/settings/applications/), with the redirect URI
`<PUBLIC_URL>/oauth/callback`. The plugin asks for the scopes `deposit:write` and `user:email`.

### Environment variables

| Variable | Description |
| -------- | ----------- |
| `DATABASE_URL` | PostgreSQL connection string. |
| `PUBLIC_URL` | Address of the service as the browser sees it, e.g. `https://example.org/gateway/plugins/896a8be2-67c3-4984-8e29-0925f45f5bf2`. |
| `ENCRYPTION_KEY` | Key encrypting stored Zenodo tokens: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. |
| `ALLOWED_API_URLS` | Comma-separated Wizard API URLs that may use the service, e.g. `https://*.fair-wizard.com/api`. `*` works in host names only. |
| `ALLOWED_APP_ORIGINS` | Origins of Wizard applications served from another origin than their API, for the sign-in window. With one instance, its origin; with several, `api-url=origin` pairs, where a `*` on both sides stands for the same name. |
| `ALLOWED_DOWNLOAD_URLS` | Optional. Origins of document storage that is not public HTTPS, e.g. `http://localhost:9000`. |
| `ZENODO_SANDBOX_CLIENT_ID`, `ZENODO_SANDBOX_CLIENT_SECRET` | Sandbox application. |
| `ZENODO_CLIENT_ID`, `ZENODO_CLIENT_SECRET` | Production application. |
| `ZENODO_SANDBOX_URL`, `ZENODO_URL` | Optional, to point elsewhere. |

List only Wizard instances you trust. Documents are downloaded from public HTTPS addresses, and
from the origins in `ALLOWED_DOWNLOAD_URLS`.

### Engine Gateway

```yaml
mounts:
  /plugins/896a8be2-67c3-4984-8e29-0925f45f5bf2:
    module: zenodo_plugin_service
    factory: create_app
```

The released UI expects the gateway at `/gateway` on the Wizard's own origin.

### Plugin

See the [Plugins](https://guide.ds-wizard.org/en/latest/more/self-hosted-dsw/configuration/plugins.html)
page in the DSW Guide. Then, in the plugin's settings, add the **eligible documents** (nothing can
be submitted before that) and, for each knowledge model version, the **maDMP template**.

## Development

```bash
cd plugin && npm ci && npm run dev          # served on port 4173
cd service && make install && make dev      # port 8000, on localhost only (HOST=… to change)
```

For the service, copy `service/.env.example` to `service/.env` and fill it in. `make dev` loads it;
the file is ignored by git.

Service checks: `make lint`, `make typecheck`, `make test`. The tests use fake Wizard and Zenodo
servers and a real PostgreSQL given by `TEST_DATABASE_URL`, **whose `public` schema they drop**.
Without it, most tests are skipped.

## Known limitations

- The **Submissions** tab is always shown, with an empty state: the SDK cannot hide a tab.
- **Submit to Zenodo** is in every document's menu; the dialog says when a document cannot be
  submitted. The wizard can filter the menu only by the organization's settings as they were when
  the page loaded, which would hide documents that a workspace enables.
- The **Documents** tab does not refresh after an maDMP is generated.
- Creator attribution is set on new drafts only; updates leave it to Zenodo.
- A published record's next version is found when you choose to create it, not listed beforehand.
- The interface is in English only.
- Documents over 100 MB are refused, and each file must upload within the gateway's time limit.

## Changelog

### 0.1.0

First version.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for more details.
