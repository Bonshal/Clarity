-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb;

-- Users & Channels
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS channels (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id),
    channel_id VARCHAR(50) UNIQUE NOT NULL, -- YouTube ID
    title VARCHAR(255),
    access_token TEXT, -- Encrypted
    refresh_token TEXT, -- Encrypted
    last_synced_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS videos (
    id SERIAL PRIMARY KEY,
    channel_id INT REFERENCES channels(id),
    video_id VARCHAR(50) UNIQUE NOT NULL,
    title TEXT,
    published_at TIMESTAMPTZ,
    metadata JSONB, -- Tags, category, etc.
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Time-Series Metrics (Hypertable)
CREATE TABLE IF NOT EXISTS video_metrics_daily (
    time TIMESTAMPTZ NOT NULL,
    video_id INT REFERENCES videos(id),
    views INT,
    impressions INT,
    ctr DOUBLE PRECISION,
    avg_view_duration INT, 
    likes INT,
    comments INT,
    UNIQUE(time, video_id)
);

-- Convert to hypertable
SELECT create_hypertable('video_metrics_daily', 'time', if_not_exists => TRUE);

-- Features for ML
CREATE TABLE IF NOT EXISTS video_features (
    time TIMESTAMPTZ NOT NULL,
    video_id INT REFERENCES videos(id),
    views_velocity_24h DOUBLE PRECISION,
    ctr_3d_rolling_avg DOUBLE PRECISION,
    impressions_7d_trend DOUBLE PRECISION,
    features_json JSONB, -- For extra flexible features
    PRIMARY KEY (time, video_id)
);

-- Predictions
CREATE TABLE IF NOT EXISTS predictions (
    id SERIAL PRIMARY KEY,
    generated_at TIMESTAMPTZ DEFAULT NOW(),
    target_date TIMESTAMPTZ NOT NULL,
    video_id INT REFERENCES videos(id),
    predicted_views INT,
    lower_bound INT,
    upper_bound INT,
    model_version VARCHAR(50)
);

-- Alerts
CREATE TABLE IF NOT EXISTS alerts (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id),
    video_id INT REFERENCES videos(id),
    type VARCHAR(50), -- 'DROP_RISK', 'OPPORTUNITY'
    payload JSONB,
    is_read BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Competitor Tracking Tables
CREATE TABLE IF NOT EXISTS competitors (
    id SERIAL PRIMARY KEY,
    channel_id TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    thumbnail_url TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS competitor_videos (
    video_id TEXT PRIMARY KEY,
    competitor_id INTEGER REFERENCES competitors(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    published_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS competitor_snapshots (
    id SERIAL PRIMARY KEY,
    video_id TEXT REFERENCES competitor_videos(video_id) ON DELETE CASCADE,
    view_count BIGINT NOT NULL,
    like_count BIGINT,
    comment_count BIGINT,
    captured_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for fast VPH calculation (latest snapshots)
CREATE INDEX IF NOT EXISTS idx_competitor_snapshots_video_date ON competitor_snapshots(video_id, captured_at DESC);
