-- Apply separately to the confirmed Railway Demo database before enabling paid AI.
CREATE TABLE IF NOT EXISTS ai_daily_usage (
    usage_date DATE NOT NULL PRIMARY KEY,
    reserved_requests INT UNSIGNED NOT NULL DEFAULT 0
) ENGINE=InnoDB;
