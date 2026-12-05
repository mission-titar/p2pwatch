-- migration: copy-before
-- local.db, migration 0019: drop the notification outbox (v5 lot 4d, block 100).
-- The outbox lives in memory only: the notifications left at a stop are lost.

DROP TABLE pending_notifications;
