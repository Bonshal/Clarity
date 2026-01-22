import os
import pandas as pd
import json
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
from datetime import datetime, timedelta

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/clairity")

class AlertEngine:
    def __init__(self):
        self.engine = create_engine(DATABASE_URL)

    def check_for_drops(self, video_id, forecast_df, threshold_percent=0.10):
        """
        Check if the immediate forecast drops significantly below the recent average.
        threshold_percent: 0.10 means a 10% drop triggers an alert.
        """
        # Get recent history (last 7 days average)
        # In a real app, we'd pass this in or fetch it.
        # For MVP, let's assume we have it or fetch smoothly.
        
        # Simplified logic: Check if tomorrow's prediction is < 90% of today's view count
        # (This is a naive check; better is vs. 7-day rolling average)
        
        # Fetch last actual data point
        query = text("SELECT views FROM video_metrics_daily WHERE video_id = :vid ORDER BY time DESC LIMIT 1")
        with self.engine.connect() as conn:
            result = conn.execute(query, {"vid": video_id}).fetchone()
        
        if not result:
            return None

        last_actual_views = result[0]
        if last_actual_views == 0:
            return None

        # Look at next 3 days of forecast
        next_3_days = forecast_df.head(3)
        avg_predicted = next_3_days['yhat'].mean()
        
        drop_magnitude = (last_actual_views - avg_predicted) / last_actual_views
        
        if drop_magnitude > threshold_percent:
            recommendation = "Optimize Thumbnail & Title" if drop_magnitude > 0.15 else "Share on Community Tab"
            
            return {
                "type": "DROP_RISK",
                "severity": "HIGH" if drop_magnitude > 0.2 else "MEDIUM",
                "details": {
                    "last_actual": int(last_actual_views),
                    "predicted_avg": int(avg_predicted),
                    "drop_percent": round(drop_magnitude * 100, 1),
                    "recommendation": recommendation
                }
            }
        
        return None

    def save_alert(self, video_id, alert_data):
        """
        Save alert to database.
        """
        query = text("""
            INSERT INTO alerts (user_id, video_id, type, payload, is_read, created_at)
            VALUES (:uid, :vid, :type, :payload, FALSE, NOW())
        """)
        
        # We need user_id. For MVP, we might join or just look it up.
        # Fetch owner of video
        with self.engine.connect() as conn:
            owner_res = conn.execute(text("SELECT channel_id FROM videos WHERE id = :vid"), {"vid": video_id}).fetchone()
            if not owner_res:
                return
            
            # channel_id in videos table refers to channels.id
            channel_pk = owner_res[0]
            
            user_res = conn.execute(text("SELECT user_id FROM channels WHERE id = :cid"), {"cid": channel_pk}).fetchone()
            if not user_res:
                # Fallback if channel has no user (metrics only)
                user_id = 1 # Demo user
            else:
                user_id = user_res[0]

            conn.execute(query, {
                "uid": user_id,
                "vid": video_id,
                "type": alert_data['type'],
                "payload": json.dumps(alert_data['details'])
            })
            conn.commit()
            print(f"Alert generated for video {video_id}: {alert_data['type']}")

if __name__ == "__main__":
    # Test runner
    print("Alert Engine Initialized")
