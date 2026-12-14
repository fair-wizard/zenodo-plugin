-- Zenodo OAuth connections: one per Wizard user and Zenodo destination.
CREATE TABLE p_896a8be2_connections (
    api_url         text        NOT NULL,
    tenant_uuid     text        NOT NULL,
    user_uuid       text        NOT NULL,
    destination     text        NOT NULL,
    zenodo_user_id  text        NOT NULL,
    zenodo_email    text,
    access_token    text        NOT NULL, -- encrypted
    refresh_token   text,                 -- encrypted
    expires_at      timestamptz,
    PRIMARY KEY (api_url, tenant_uuid, user_uuid, destination)
);

-- Pending OAuth sign-ins.
CREATE TABLE p_896a8be2_oauth_states (
    state_hash      text        PRIMARY KEY,
    api_url         text        NOT NULL,
    tenant_uuid     text        NOT NULL,
    user_uuid       text        NOT NULL,
    destination     text        NOT NULL,
    app_origin      text        NOT NULL,
    expires_at      timestamptz NOT NULL
);

-- Upload attempts and their history.
CREATE TABLE p_896a8be2_submissions (
    id              uuid        PRIMARY KEY,
    api_url         text        NOT NULL,
    tenant_uuid     text        NOT NULL,
    project_uuid    text        NOT NULL,
    document_uuid   text        NOT NULL,
    user_uuid       text        NOT NULL,
    user_name       text        NOT NULL,
    destination     text        NOT NULL,
    zenodo_user_id  text        NOT NULL,
    zenodo_account  text        NOT NULL,
    action          text        NOT NULL, -- create | update | newVersion
    state           text        NOT NULL, -- pending | done | discarded
    deposition_id   text,
    draft_url       text,
    bucket_url      text,
    files           jsonb       NOT NULL,
    sent_metadata   jsonb       NOT NULL, -- what the plugin asked Zenodo to set
    seen_metadata   jsonb,                -- what Zenodo showed after the write
    metadata_write  boolean     NOT NULL,
    metadata_skipped boolean    NOT NULL DEFAULT false,
    community       jsonb,
    community_status text,                -- selected | failed
    error           text,
    draft_requested_at timestamptz,
    locked_until    timestamptz,
    remote_state    text,
    checked_at      timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

-- A repeated click or retry returns the unfinished attempt instead of a new one.
CREATE UNIQUE INDEX p_896a8be2_submissions_unfinished
    ON p_896a8be2_submissions (api_url, tenant_uuid, user_uuid, destination, document_uuid)
    WHERE state = 'pending';

CREATE INDEX p_896a8be2_submissions_project
    ON p_896a8be2_submissions (api_url, tenant_uuid, project_uuid);
