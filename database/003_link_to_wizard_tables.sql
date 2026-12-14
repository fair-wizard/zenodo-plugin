-- Ties the plugin's records to the wizard's, where this is the wizard's
-- database: what is deleted there is then deleted here too. On a database of
-- its own the service works the same, but nothing is deleted along.

BEGIN;

ALTER TABLE p_896a8be2_connections
    ALTER COLUMN tenant_uuid TYPE uuid USING tenant_uuid::uuid,
    ALTER COLUMN user_uuid TYPE uuid USING user_uuid::uuid;

ALTER TABLE p_896a8be2_oauth_states
    ALTER COLUMN tenant_uuid TYPE uuid USING tenant_uuid::uuid,
    ALTER COLUMN user_uuid TYPE uuid USING user_uuid::uuid;

ALTER TABLE p_896a8be2_submissions
    ALTER COLUMN tenant_uuid TYPE uuid USING tenant_uuid::uuid,
    ALTER COLUMN project_uuid TYPE uuid USING project_uuid::uuid,
    ALTER COLUMN document_uuid TYPE uuid USING document_uuid::uuid,
    ALTER COLUMN user_uuid TYPE uuid USING user_uuid::uuid,
    -- Cleared when the user is deleted.
    ALTER COLUMN user_uuid DROP NOT NULL;

-- A deleted user's submissions stay in the project, without the person.
CREATE FUNCTION p_896a8be2_forget_user() RETURNS trigger AS $$
BEGIN
    NEW.user_name := 'Deleted user';
    NEW.zenodo_user_id := '';
    NEW.zenodo_account := '';
    NEW.sent_metadata := NEW.sent_metadata - 'creators';
    NEW.seen_metadata := NEW.seen_metadata - 'creators';
    NEW.written_metadata := NEW.written_metadata - 'creators';
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

CREATE TRIGGER p_896a8be2_submissions_forget_user
    BEFORE UPDATE OF user_uuid ON p_896a8be2_submissions
    FOR EACH ROW
    WHEN (OLD.user_uuid IS NOT NULL AND NEW.user_uuid IS NULL)
    EXECUTE FUNCTION p_896a8be2_forget_user();

DO $$
DECLARE
    found int;
BEGIN
    SELECT count(to_regclass(name)) INTO found
    FROM unnest(ARRAY['tenant', 'user_entity', 'project', 'document']) AS name;

    IF found = 0 THEN
        RAISE NOTICE 'No wizard tables here: records are not deleted with the wizard''s.';
        RETURN;
    ELSIF found < 4 THEN
        RAISE EXCEPTION 'Only some of the wizard tables are here.';
    END IF;

    ALTER TABLE p_896a8be2_connections
        ADD FOREIGN KEY (tenant_uuid) REFERENCES tenant (uuid) ON DELETE CASCADE,
        ADD FOREIGN KEY (user_uuid) REFERENCES user_entity (uuid) ON DELETE CASCADE;

    ALTER TABLE p_896a8be2_oauth_states
        ADD FOREIGN KEY (tenant_uuid) REFERENCES tenant (uuid) ON DELETE CASCADE,
        ADD FOREIGN KEY (user_uuid) REFERENCES user_entity (uuid) ON DELETE CASCADE;

    ALTER TABLE p_896a8be2_submissions
        ADD FOREIGN KEY (tenant_uuid) REFERENCES tenant (uuid) ON DELETE CASCADE,
        ADD FOREIGN KEY (project_uuid) REFERENCES project (uuid) ON DELETE CASCADE,
        ADD FOREIGN KEY (document_uuid) REFERENCES document (uuid) ON DELETE CASCADE,
        ADD FOREIGN KEY (user_uuid) REFERENCES user_entity (uuid) ON DELETE SET NULL;
END
$$;

-- For the cascades, and so that deleting in the wizard stays quick.
CREATE INDEX p_896a8be2_submissions_document
    ON p_896a8be2_submissions (document_uuid);
CREATE INDEX p_896a8be2_submissions_user
    ON p_896a8be2_submissions (user_uuid);

COMMIT;
