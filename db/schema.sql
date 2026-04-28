-- ─────────────────────────────────────────────────────────────────────────
-- Multi-Language Voice OTP Gateway — Database Schema
-- Compatible with: MariaDB 10.6+ / PostgreSQL 14+
-- ─────────────────────────────────────────────────────────────────────────

CREATE DATABASE IF NOT EXISTS otp_gateway
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE otp_gateway;

-- ── Table: language_routing ───────────────────────────────────────────────
-- Maps country dial prefixes to language sound directories
CREATE TABLE IF NOT EXISTS language_routing (
  id              INT UNSIGNED     AUTO_INCREMENT PRIMARY KEY,
  country_prefix  VARCHAR(10)      NOT NULL UNIQUE
                  COMMENT 'E.164 prefix, e.g. +880, +971, +1',
  language_code   VARCHAR(10)      NOT NULL
                  COMMENT 'ISO 639-1 code: bn, ar, en, hi',
  sound_dir       VARCHAR(255)     NOT NULL
                  COMMENT 'Absolute path to language sound dir',
  greeting_file   VARCHAR(255)     DEFAULT NULL
                  COMMENT 'Absolute path to local greeting WAV',
  language_name   VARCHAR(80)      NOT NULL
                  COMMENT 'Human-readable name: Bengali, Arabic',
  is_active       TINYINT(1)       NOT NULL DEFAULT 1,
  priority        SMALLINT         NOT NULL DEFAULT 100
                  COMMENT 'Lower value = matched first',
  created_at      DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP
                  ON UPDATE CURRENT_TIMESTAMP,

  INDEX idx_prefix  (country_prefix),
  INDEX idx_lang    (language_code),
  INDEX idx_active  (is_active, priority)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Seed: default language mappings
INSERT IGNORE INTO language_routing
  (country_prefix, language_code, sound_dir, language_name, priority) VALUES
  ('+880', 'bn', '/var/lib/asterisk/sounds/bn/', 'Bengali',    10),
  ('+971', 'ar', '/var/lib/asterisk/sounds/ar/', 'Arabic',     10),
  ('+966', 'ar', '/var/lib/asterisk/sounds/ar/', 'Arabic (SA)',20),
  ('+974', 'ar', '/var/lib/asterisk/sounds/ar/', 'Arabic (QA)',20),
  ('+91',  'hi', '/var/lib/asterisk/sounds/hi/', 'Hindi',      10),
  ('+92',  'en', '/var/lib/asterisk/sounds/en/', 'English',    10),
  ('+1',   'en', '/var/lib/asterisk/sounds/en/', 'English',    10),
  ('+44',  'en', '/var/lib/asterisk/sounds/en/', 'English',    10);


-- ── Table: call_logs ──────────────────────────────────────────────────────
-- Full lifecycle tracking for every OTP call attempt
CREATE TABLE IF NOT EXISTS call_logs (
  id              BIGINT UNSIGNED  AUTO_INCREMENT PRIMARY KEY,
  call_uuid       CHAR(36)         NOT NULL UNIQUE
                  COMMENT 'UUID4 per call attempt',
  otp_request_id  VARCHAR(64)      NOT NULL
                  COMMENT 'External client correlation ID',
  msisdn          VARCHAR(20)      NOT NULL
                  COMMENT 'Destination phone in E.164 format',
  otp_code        VARCHAR(20)      NOT NULL
                  COMMENT 'OTP digits/letters to be voiced',
  country_prefix  VARCHAR(10)      NOT NULL,
  language_code   VARCHAR(10)      NOT NULL,
  attempt_number  TINYINT          NOT NULL DEFAULT 1
                  COMMENT '1 = first, 2 = first retry, 3 = second retry',
  dial_status     ENUM(
                    'INITIATED','RINGING','ANSWERED',
                    'BUSY','NO_ANSWER','FAILED','CONGESTION','CANCEL'
                  ) NOT NULL DEFAULT 'INITIATED',
  dlr_status      ENUM('PENDING','SUCCESS','FAILED','TIMEOUT')
                  NOT NULL DEFAULT 'PENDING',
  dlr_sent_at     DATETIME         DEFAULT NULL,
  dlr_endpoint    VARCHAR(512)     DEFAULT NULL
                  COMMENT 'HTTP callback URL for DLR push',
  asterisk_uid    VARCHAR(64)      DEFAULT NULL
                  COMMENT 'Asterisk internal UniqueID',
  duration_secs   SMALLINT         DEFAULT NULL
                  COMMENT 'Answered call duration in seconds',
  hangup_cause    VARCHAR(40)      DEFAULT NULL,
  initiated_at    DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
  answered_at     DATETIME         DEFAULT NULL,
  completed_at    DATETIME         DEFAULT NULL,

  INDEX idx_uuid       (call_uuid),
  INDEX idx_request    (otp_request_id),
  INDEX idx_msisdn     (msisdn),
  INDEX idx_dlr_status (dlr_status, initiated_at),
  INDEX idx_dial       (dial_status, initiated_at),
  INDEX idx_attempt    (otp_request_id, attempt_number),
  INDEX idx_date       (initiated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  ROW_FORMAT=COMPRESSED;


-- ── Table: system_metrics ─────────────────────────────────────────────────
-- Periodic snapshots of server health (recorded by metrics background task)
CREATE TABLE IF NOT EXISTS system_metrics (
  id              BIGINT UNSIGNED  AUTO_INCREMENT PRIMARY KEY,
  recorded_at     DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ip_address      VARCHAR(45)      NOT NULL,
  os_version      VARCHAR(100)     NOT NULL,
  total_ram_mb    INT              NOT NULL,
  used_ram_mb     INT              NOT NULL,
  cpu_percent     DECIMAL(5,2)     NOT NULL,
  disk_used_gb    DECIMAL(8,2)     NOT NULL,
  disk_total_gb   DECIMAL(8,2)     NOT NULL,
  active_calls    SMALLINT         NOT NULL DEFAULT 0,
  calls_last_hour INT              NOT NULL DEFAULT 0,
  dlr_pending     INT              NOT NULL DEFAULT 0,
  asterisk_peers  SMALLINT         NOT NULL DEFAULT 0,

  INDEX idx_time (recorded_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
  PARTITION BY RANGE (TO_DAYS(recorded_at)) (
    PARTITION p2024 VALUES LESS THAN (TO_DAYS('2025-01-01')),
    PARTITION p2025 VALUES LESS THAN (TO_DAYS('2026-01-01')),
    PARTITION p2026 VALUES LESS THAN (TO_DAYS('2027-01-01')),
    PARTITION pfuture VALUES LESS THAN MAXVALUE
  );


-- ── Table: admin_users ────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS admin_users (
  id              INT UNSIGNED     AUTO_INCREMENT PRIMARY KEY,
  username        VARCHAR(50)      NOT NULL UNIQUE,
  password_hash   VARCHAR(255)     NOT NULL COMMENT 'bcrypt hash',
  is_active       TINYINT(1)       NOT NULL DEFAULT 1,
  last_login      DATETIME         DEFAULT NULL,
  created_at      DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


-- ── Table: routing_mode ───────────────────────────────────────────────────
-- Stores current routing mode: auto or manual override
CREATE TABLE IF NOT EXISTS routing_mode (
  id              INT              NOT NULL PRIMARY KEY DEFAULT 1,
  mode            ENUM('auto','manual') NOT NULL DEFAULT 'auto',
  forced_lang     VARCHAR(10)      DEFAULT NULL
                  COMMENT 'Language code when mode=manual',
  updated_at      DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP
                  ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT single_row CHECK (id = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT IGNORE INTO routing_mode (id, mode) VALUES (1, 'auto');
