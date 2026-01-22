import os
import pandas as pd
import pickle
import json
from prophet import Prophet
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/clairity")
MODEL_DIR = os.getenv("MODEL_DIR", "./models")

os.makedirs(MODEL_DIR, exist_ok=True)

class ModelTrainer:
    def __init__(self):
        self.engine = create_engine(DATABASE_URL)

    def fetch_training_data(self, video_id):
        """
        Fetch time and views for Prophet.
        Prophet needs columns 'ds' (date) and 'y' (value).
        """
        query = text("""
            SELECT time as ds, views as y
            FROM video_metrics_daily
            WHERE video_id = :video_id
            ORDER BY time ASC
        """)
        
        with self.engine.connect() as conn:
            df = pd.read_sql(query, conn, params={"video_id": video_id})
        
        return df

    def train_model(self, video_id, df):
        """
        Train a Prophet model for a single video.
        """
        if len(df) < 14: # Need at least 2 weeks of data for meaningful weekly seasonality
            print(f"Skipping video {video_id}: Not enough data ({len(df)} rows)")
            return None
        
        # Prophet config
        m = Prophet(
            yearly_seasonality=False,
            weekly_seasonality=True,
            daily_seasonality=False,
            changepoint_prior_scale=0.05
        )
        
        m.fit(df)
        return m

    def save_model(self, video_id, model):
        """
        Save model to disk (or S3 in production).
        """
        path = os.path.join(MODEL_DIR, f"prophet_video_{video_id}.pkl")
        with open(path, "wb") as f:
            pickle.dump(model, f)
        print(f"Saved model to {path}")

    def run_batch_training(self):
        """
        Iterate over all active videos and train models.
        """
        # Get list of videos
        with self.engine.connect() as conn:
            videos = pd.read_sql("SELECT id FROM videos", conn)['id'].tolist()
        
        print(f"Found {len(videos)} videos to train.")
        
        for vid in videos:
            try:
                print(f"Training for video {vid}...")
                df = self.fetch_training_data(vid)
                model = self.train_model(vid, df)
                if model:
                    self.save_model(vid, model)
            except Exception as e:
                print(f"Error training video {vid}: {e}")

if __name__ == "__main__":
    trainer = ModelTrainer()
    trainer.run_batch_training()
