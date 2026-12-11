CREATE TABLE rearrangement_slips (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scene_code text NOT NULL REFERENCES flag_presentations(code),
    base_turn_id bigint NOT NULL REFERENCES presentation_turns(id),
    requested_by text NOT NULL REFERENCES users(username),
    feasible boolean NOT NULL,
    kind text CHECK (kind IN ('swap', 'borrow')),
    stops smallint CHECK (stops IN (1, 2)),
    placements jsonb NOT NULL,
    inferred_cue text CHECK (inferred_cue IN ('entry', 'pause', 'circle')),
    cue_probability numeric(8,7) CHECK (cue_probability BETWEEN 0 AND 1),
    adopted_turn_id bigint UNIQUE REFERENCES presentation_turns(id),
    adopted_by text REFERENCES users(username),
    adopted_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    -- One slip per rejected layout: re-requesting the same lesson returns it.
    UNIQUE (base_turn_id),
    CHECK (feasible OR jsonb_array_length(placements) = 0),
    CHECK (NOT feasible OR jsonb_array_length(placements) >= 2)
);
CREATE INDEX rearrangement_slips_scene ON rearrangement_slips(scene_code, id);
