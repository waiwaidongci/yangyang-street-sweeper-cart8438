-- Two approved brush-life model versions, their trial and regular shift
-- tickets, and the stop-issue bookkeeping.

CREATE TABLE model_versions (
    id uuid PRIMARY KEY,
    version_number bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    name text NOT NULL UNIQUE,
    run_id uuid NOT NULL UNIQUE REFERENCES runs(id),
    registered_by uuid REFERENCES users(id),
    registered_at timestamptz NOT NULL DEFAULT now(),
    stopped_at timestamptz,
    stopped_by uuid REFERENCES users(id),
    stop_report jsonb,
    CHECK ((stopped_at IS NULL) = (stop_report IS NULL)),
    CHECK ((stopped_at IS NULL) = (stopped_by IS NULL))
);

-- A ticket records the order as dispatched (original_version_id,
-- original_window_km). A stop-issue may switch an unstarted ticket back to the
-- baseline version in place: current_version_id/current_window_km then differ,
-- switched_at is set, and the ticket stops counting as a trial. start freezes
-- started_version_id from the version in force, so a measurement is grouped
-- under the model the shift actually began with. Only trial = true rows enter
-- trial pairing; a switched ticket never backfills a pair.
CREATE TABLE trial_shifts (
    id uuid PRIMARY KEY,
    segment_id text NOT NULL CHECK (char_length(segment_id) BETWEEN 1 AND 48),
    trial boolean NOT NULL DEFAULT false,
    state text NOT NULL DEFAULT 'issued'
        CHECK (state IN ('issued', 'started', 'completed', 'cancelled')),
    original_version_id uuid NOT NULL REFERENCES model_versions(id),
    original_window_km double precision NOT NULL CHECK (original_window_km >= 0),
    current_version_id uuid NOT NULL REFERENCES model_versions(id),
    current_window_km double precision NOT NULL CHECK (current_window_km >= 0),
    service_cost double precision NOT NULL CHECK (service_cost BETWEEN 1 AND 8),
    started_version_id uuid REFERENCES model_versions(id),
    measured_km double precision CHECK (measured_km IS NULL OR measured_km >= 0),
    measured_at timestamptz,
    switched_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    completed_at timestamptz,
    cancelled_at timestamptz,
    CHECK ((state IN ('started', 'completed')) = (started_at IS NOT NULL)),
    CHECK ((state IN ('started', 'completed')) = (started_version_id IS NOT NULL)),
    CHECK (started_version_id IS NULL OR started_version_id = current_version_id),
    CHECK ((state = 'completed') = (measured_km IS NOT NULL)),
    CHECK ((state = 'completed') = (measured_at IS NOT NULL)),
    CHECK ((state = 'completed') = (completed_at IS NOT NULL)),
    CHECK ((state = 'cancelled') = (cancelled_at IS NOT NULL)),
    CHECK (switched_at IS NULL
           OR (state <> 'cancelled'
               AND current_version_id <> original_version_id
               AND NOT trial)),
    CHECK (switched_at IS NOT NULL
           OR (current_version_id = original_version_id
               AND current_window_km = original_window_km))
);

-- One live trial ticket per segment and version. Cancelling frees the slot.
CREATE UNIQUE INDEX trial_shifts_one_trial
    ON trial_shifts (segment_id, original_version_id)
    WHERE trial AND state <> 'cancelled';
CREATE INDEX trial_shifts_segment ON trial_shifts (segment_id, created_at DESC, id DESC);
CREATE INDEX trial_shifts_original ON trial_shifts (original_version_id, created_at, id);
CREATE INDEX trial_shifts_open ON trial_shifts (current_version_id)
    WHERE state = 'issued';
CREATE INDEX trial_shifts_measured ON trial_shifts (started_version_id, segment_id)
    WHERE state = 'completed' AND trial;
