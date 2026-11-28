-- migration: copy-before
-- local.db, migration 0018: drop the policy fingerprint (v5 lot 4c, block 165).
-- Every start reevaluates the catalog: no state outside it says whether its decisions are current.

DROP TABLE reevaluation_state;
