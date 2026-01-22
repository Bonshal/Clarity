# YouTube Predictive Visibility Platform - Project Blueprint

**Project Name:** Clairity (System Name)
**Goal:** Build a predictive analytics platform for YouTube creators to forecast visibility and issue actionable alerts.

---

## 1. System Architecture Overview

The system is designed as a distributed, event-driven architecture to handle high-volume time-series data and computationally intensive ML workloads.

### High-Level Components
1.  **Frontend (Next.js)**: User dashboard, onboarding, and visualization.
2.  **API Gateway (Node.js/Next.js API)**: Authorization, orchestration, and interface between frontend and backend services.
3.  **Data Ingestion Service (Python)**: Specialized workers to fetch data from YouTube Data & Analytics APIs.
4.  **Storage Layer**:
    *   **TimescaleDB (PostgreSQL)**: Primary store for time-series metrics and relational user data.
    *   **Redis**: Job queues (Celery/BullMQ) and caching.
    *   **S3 / MinIO**: Object storage for ML model artifacts and large metadata.
5.  **ML & Intelligence Engine (Python)**:
    *   **Feature Store**: ETL pipeline to compute velocity and rolling window features.
    *   **Inference Service**: Prophet + XGBoost ensemble for forecasting.
    *   **Alerting Engine**: Logic to evaluate forecasts against safety thresholds.

### Data Flow (The "Insight Loop")
1.  **Ingestion**: Worker pulls daily metrics (views, impressions, CTR) -> Writes to `video_metrics_raw`.
2.  **Event Trigger**: Database insertion triggers a "New Data" event.
3.  **Feature Engineering**: Event triggers ETL worker -> computes rolling/velocity features -> Writes to `features` table.
4.  **Inference**:
    *   System checks if valid model exists.
    *   **Prophet** predicts Global Trend (Baseline).
    *   **XGBoost** predicts Local Residuals (Short-term fluctuations).
    *   **Ensemble Aggregator** combines these into a final forecast.
5.  **Health Check**: Forecast is converted to a "Health Score".
6.  **Alerting**: If Health Score < Threshold -> Trigger Alert (Email/Webhook) -> Update Dashboard.
7.  **Feedback**: User takes action (e.g., changes title) -> "State Reset" event marks a new period in the model.

---

## 2. Database Schema (TimescaleDB)

```sql
-- Users & Channels
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE channels (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id),
    channel_id VARCHAR(50) UNIQUE NOT NULL, -- YouTube ID
    title VARCHAR(255),
    access_token TEXT, -- Encrypted
    refresh_token TEXT, -- Encrypted
    last_synced_at TIMESTAMPTZ
);

CREATE TABLE videos (
    id SERIAL PRIMARY KEY,
    channel_id INT REFERENCES channels(id),
    video_id VARCHAR(50) UNIQUE NOT NULL,
    title TEXT,
    published_at TIMESTAMPTZ,
    metadata JSONB -- Tags, category, etc.
);

-- Time-Series Metrics (Hypertable)
CREATE TABLE video_metrics_daily (
    time TIMESTAMPTZ NOT NULL,
    video_id INT REFERENCES videos(id),
    views INT,
    impressions INT,
    ctr DOUBLE PRECISION,
    avg_view_duration INT, 
    likes INT,
    comments INT
);
SELECT create_hypertable('video_metrics_daily', 'time');

-- Features for ML
CREATE TABLE video_features (
    time TIMESTAMPTZ NOT NULL,
    video_id INT REFERENCES videos(id),
    views_velocity_24h DOUBLE PRECISION,
    ctr_3d_rolling_avg DOUBLE PRECISION,
    impressions_7d_trend DOUBLE PRECISION,
    -- ... vectors for ML
    PRIMARY KEY (time, video_id)
);

-- Predictions
CREATE TABLE predictions (
    generated_at TIMESTAMPTZ DEFAULT NOW(),
    target_date TIMESTAMPTZ NOT NULL,
    video_id INT REFERENCES videos(id),
    predicted_views INT,
    lower_bound INT,
    upper_bound INT,
    model_version VARCHAR(50)
);
```

---

## 3. Step-by-Step Development Plan

### Phase 1: Infrastructure & Scaffolding
**Goal:** A running environment with DB and basic code structure.
1.  **Repo Setup**: Monorepo recommended (Turborepo) or distinct folders `/frontend`, `/backend`, `/ml`.
2.  **Docker Compose**:
    *   Service `db`: Postgis/TimescaleDB image.
    *   Service `redis`: Alpine Redis.
    *   Service `minio` (optional): Local S3.
3.  **Migration Scripts**: Create SQL scripts for the schema above.

### Phase 2: Data Ingestion (The Foundation)
**Goal:** Pull real data from YouTube and store it.
1.  **Google Cloud Project**: Enable YouTube Data API v3 and YouTube Analytics API. Create OAuth credentials.
2.  **Auth Service**: Implement OAuth2 flow. Receive `code`, exchange for `access_token` & `refresh_token`. Store in `channels` table.
3.  **Ingestion Worker (Python)**:
    *   **Library**: `google-api-python-client`.
    *   **Job 1 - Discovery**: Fetch uploads playlist, iterate items to get `video_id`s. Upsert to `videos` table.
    *   **Job 2 - Metrics**: Query `youtubeAnalytics.reports.query` for `views,impressions,estimatedMinutesWatched` by Day.
    *   **Storage**: Batch insert into `video_metrics_daily`. Handle 429 Quota errors with exponential backoff.

### Phase 3: Feature Engineering & ML Pipeline
**Goal:** Transform raw numbers into predictions.
1.  **ETL Job**:
    *   Pull last 30 days of metrics for a video.
    *   Calculate: `velocity = (today - yesterday) / yesterday`.
    *   Calculate: `rolling_avg_7d`.
    *   Store in `video_features`.
2.  **Model Training (Baseline)**:
    *   Use `Prophet` for seasonality (weekly cycles are strong in YT).
    *   Fit model on `history_dates`, `history_views`.
3.  **Inference Endpoint (FastAPI)**:
    *   `POST /predict { video_id, days: 7 }`
    *   Load recent features.
    *   Run Model -> Return `[ { date: T+1, views: 100 }, ... ]`.

### Phase 4: Frontend & Visualization
**Goal:** User can see their data and forecasts.
1.  **Next.js App**:
    *   `/dashboard`: List of channels.
    *   `/video/[id]`: Detail view.
2.  **Charts**: Use `Recharts` or `Visx`.
    *   **Line Chart**: History (Solid line) + Forecast (Dashed line) + Confidence Interval (Shaded area).
3.  **State Management**: React Query to fetch `GET /api/videos/{id}/forecast`.

### Phase 5: The "Insight Loop" (Alerts)
**Goal:** Proactive notifications.
1.  **Health Score Algorithm**:
    *   `score = (predicted_7d_views / historical_7d_avg) * 100`.
    *   If `score < 80` (Projected 20% drop) -> **Risk**.
2.  **Alert Worker**:
    *   Run daily after Inference.
    *   If `Risk` detected -> Create `Alert` record.
    *   (MVP) Send Email via SendGrid/Resend.
3.  **Correction UI**:
    *   If Alert exists, show "Suggested Action: Change Title" on Dashboard.
    *   Button "I detailed this" -> Triggers "State Reset" (User marks intervention).
    *   Model receives "Intervention Event" to adjust future training (don't treat the jump as organic noise).

---

## 4. Key Technical Decisions
*   **Why TimescaleDB?** Standard Postgres is great, but Timescale adds automatic partitioning and time-based aggregation functions which are critical for "Compare last 7 days vs previous 7 days" queries.
*   **Why Hybrid Model (Prophet + XGBoost)?** Prophet is excellent at "Human" seasonality (weekends vs weekdays). XGBoost is excellent at "Recent Trend/Velocity" (viral spikes). Combining them gives the best of both worlds.
*   **Separation of Ingestion**: YouTube API quotas are strict. Decoupling ingestion (Worker) from presentation (Web App) ensures the dashboard never hangs while waiting for Google APIs.

## 5. Deployment Strategy
*   **Frontend**: Vercel or Docker container.
*   **Backend/Workers**: Kubernetes or simple Docker Compose on a VPS (Hetzner/DigitalOcean) for MVP.
*   **Database**: Managed Neon/Timescale Cloud or self-hosted Docker on VPS with volume backups.
