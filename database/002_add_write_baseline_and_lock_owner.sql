-- What was really written to Zenodo, as opposed to what an attempt set out to
-- write, and who holds an attempt's lock.
ALTER TABLE p_896a8be2_submissions
    ADD COLUMN written_metadata jsonb,
    ADD COLUMN written_at timestamptz,
    ADD COLUMN lock_token text;

-- Whom a sign-in would give access, to ask before handing it over.
ALTER TABLE p_896a8be2_oauth_states ADD COLUMN user_name text;

UPDATE p_896a8be2_submissions
SET written_metadata = sent_metadata, written_at = created_at
WHERE bucket_url IS NOT NULL
    AND NOT metadata_skipped
    AND (action = 'create' OR NOT metadata_write);
