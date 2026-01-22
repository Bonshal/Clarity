import os
import pandas as pd
import numpy as np
import json
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/clairity")

class FeatureEngineer:
    def __init__(self):
        self.engine = create_engine(DATABASE_URL)

    def fetch_raw_data(self, video_id=None, lookback_days=30):
        """
        Fetch raw metrics for a video or all videos.
        Returns a DataFrame.
        """
        query = """
            SELECT time, video_id, views, ctr, impressions
            FROM video_metrics_daily
            WHERE time > NOW() - INTERVAL ':days days'
        """
        if video_id:
            query += f" AND video_id = {video_id}"
        
        query += " ORDER BY video_id, time ASC"
        
        with self.engine.connect() as conn:
            df = pd.read_sql(text(query.replace(":days", str(lookback_days))), conn)
        
        return df

    def compute_features(self, df):
        """
        Compute velocity and rolling features on a DataFrame.
        Expects df to be sorted by time.
        """
        if df.empty:
            return df
            
        # Ensure proper types
        df['time'] = pd.to_datetime(df['time'])
        df = df.sort_values(by=['video_id', 'time'])
        
        # Group by video for window operations
        grouped = df.groupby('video_id')

        # 1. Velocity (Raw Change)
        df['views_velocity_24h'] = grouped['views'].diff()
        
        # 2. Rolling Averages
        # Rolling match requires time index or ensuring sorted rows
        df['ctr_3d_rolling_avg'] = grouped['ctr'].transform(lambda x: x.rolling(window=3, min_periods=1).mean())
        df['views_7d_rolling_avg'] = grouped['views'].transform(lambda x: x.rolling(window=7, min_periods=1).mean())
        
        # 3. Trends (Slope of last 7 days) - Simplified as (Today - 7DaysAgo) / 7DaysAgo
        df['impressions_7d_trend'] = grouped['impressions'].transform(lambda x: x.pct_change(periods=7))
        
        # Fill NaNs
        df = df.fillna(0)
        
        return df

    def save_features(self, df):
        """
        Save computed features to video_features table.
        """
        if df.empty:
            return

        # Prepare records for insertion
        records = df.to_dict('records')
        
        # We use raw SQL for upsert-like behavior or SQLAlchemy
        # Ideally, we should use ON CONFLICT UPDATE in Postgres
        
        with self.engine.connect() as conn:
            for row in records:
                # Prepare JSON for extra features
                extra_features = {
                    'views_7d_avg': row['views_7d_rolling_avg']
                }
                
                query = text("""
                    INSERT INTO video_features 
                    (time, video_id, views_velocity_24h, ctr_3d_rolling_avg, impressions_7d_trend, features_json)
                    VALUES (:time, :video_id, :vel, :ctr_avg, :imp_trend, :json)
                    ON CONFLICT (time, video_id) DO UPDATE SET
                        views_velocity_24h = EXCLUDED.views_velocity_24h,
                        ctr_3d_rolling_avg = EXCLUDED.ctr_3d_rolling_avg,
                        impressions_7d_trend = EXCLUDED.impressions_7d_trend,
                        features_json = EXCLUDED.features_json;
                """)
                
                conn.execute(query, {
                    "time": row['time'],
                    "video_id": row['video_id'],
                    "vel": row['views_velocity_24h'],
                    "ctr_avg": row['ctr_3d_rolling_avg'],
                    "imp_trend": row['impressions_7d_trend'],
                    "json": json.dumps(extra_features)
                })
            conn.commit()
            print(f"Saved features for {len(records)} rows.")

    def run_pipeline(self):
        print("Starting Feature Engineering Pipeline...")
        # 1. Fetch
        df = self.fetch_raw_data(lookback_days=30)
        print(f"Fetched {len(df)} rows.")
        
        # 2. Compute
        df_features = self.compute_features(df)
        
        # 3. Save
        self.save_features(df_features)
        print("Pipeline Complete.")

if __name__ == "__main__":
    fe = FeatureEngineer()
    fe.run_pipeline()
