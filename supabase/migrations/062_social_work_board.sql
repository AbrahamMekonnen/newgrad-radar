-- Migration: 062_social_work_board
-- Adds a second "field" of jobs (social work) next to the tech board, and
-- opt-in progress sharing between two accounts.

-- 1. Which board a job belongs to. Every existing row stays 'tech'.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS job_field text NOT NULL DEFAULT 'tech';
ALTER TABLE jobs DROP CONSTRAINT IF EXISTS jobs_job_field_check;
ALTER TABLE jobs ADD CONSTRAINT jobs_job_field_check CHECK (job_field IN ('tech', 'social_work'));
CREATE INDEX IF NOT EXISTS idx_jobs_social_work ON jobs (posted DESC) WHERE job_field = 'social_work' AND is_active;

-- 2. Tech job alerts must not fire on social work jobs.
CREATE OR REPLACE FUNCTION public.process_new_job_alerts()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
  IF NEW.job_field <> 'tech' THEN
    RETURN NEW;
  END IF;
  INSERT INTO alert_matches(alert_id, job_id, delivery_mode)
  SELECT m.alert_id, NEW.id, m.delivery_mode FROM match_job_to_alerts(NEW.id) m
  ON CONFLICT (alert_id, job_id) DO NOTHING;
  UPDATE job_alerts SET last_triggered_at = NOW(), trigger_count = trigger_count + 1, updated_at = NOW()
  WHERE id IN (SELECT m.alert_id FROM match_job_to_alerts(NEW.id) m);
  RETURN NEW;
END;
$$;

-- 3. Progress sharing. Only the owner can start a share (through the function
--    below); either side can end it.
CREATE TABLE IF NOT EXISTS progress_shares (
  owner_id     uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  viewer_id    uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  owner_name   text NOT NULL,
  viewer_email text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, viewer_id),
  CHECK (owner_id <> viewer_id)
);
ALTER TABLE progress_shares ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Read own shares" ON progress_shares;
CREATE POLICY "Read own shares" ON progress_shares FOR SELECT TO authenticated
  USING ((SELECT auth.uid()) IN (owner_id, viewer_id));
DROP POLICY IF EXISTS "End own shares" ON progress_shares;
CREATE POLICY "End own shares" ON progress_shares FOR DELETE TO authenticated
  USING ((SELECT auth.uid()) IN (owner_id, viewer_id));
REVOKE ALL ON progress_shares FROM anon, authenticated;
GRANT SELECT, DELETE ON progress_shares TO authenticated;

CREATE OR REPLACE FUNCTION public.share_progress(p_viewer_email text, p_name text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE v_viewer uuid;
BEGIN
  IF auth.uid() IS NULL THEN RAISE EXCEPTION 'Sign in first'; END IF;
  SELECT id INTO v_viewer FROM auth.users WHERE lower(email) = lower(trim(p_viewer_email));
  IF v_viewer IS NULL OR v_viewer = auth.uid() THEN
    RAISE EXCEPTION 'No other account uses that email';
  END IF;
  INSERT INTO public.progress_shares (owner_id, viewer_id, owner_name, viewer_email)
  VALUES (auth.uid(), v_viewer, left(coalesce(nullif(trim(p_name), ''), 'Someone'), 60), lower(trim(p_viewer_email)))
  ON CONFLICT (owner_id, viewer_id) DO UPDATE SET owner_name = excluded.owner_name;
END;
$$;

-- What a viewer sees: social work applications only, never private notes.
CREATE OR REPLACE FUNCTION public.get_shared_progress()
RETURNS TABLE (owner_id uuid, owner_name text, job_id text, title text, company_name text,
               location text, url text, status text, applied_at date, updated_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT p.owner_id, p.owner_name, j.id, j.title, j.company_name, j.location, j.url,
         s.status, s.applied_at::date, s.updated_at
  FROM public.progress_shares p
  LEFT JOIN (public.saved_jobs s JOIN public.jobs j ON j.id = s.job_id AND j.job_field = 'social_work')
    ON s.user_id = p.owner_id
  WHERE p.viewer_id = auth.uid()
  ORDER BY p.owner_name, s.applied_at DESC NULLS LAST, s.updated_at DESC;
$$;
REVOKE EXECUTE ON FUNCTION public.share_progress(text, text) FROM PUBLIC, anon;
REVOKE EXECUTE ON FUNCTION public.get_shared_progress() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.share_progress(text, text) TO authenticated;
GRANT EXECUTE ON FUNCTION public.get_shared_progress() TO authenticated;
