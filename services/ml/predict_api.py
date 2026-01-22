import os
import pickle
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from prophet import Prophet
from datetime import datetime, timedelta

app = FastAPI(title="Clairity Inference API")

MODEL_DIR = os.getenv("MODEL_DIR", "./models")

class ForecastRequest(BaseModel):
    video_id: int
    days: int = 7

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/predict")
def predict_forecast(req: ForecastRequest):
    """
    Load model and generate forecast.
    """
    model_path = os.path.join(MODEL_DIR, f"prophet_video_{req.video_id}.pkl")
    
    if not os.path.exists(model_path):
        # In a real system, we might fall back to a global model or simpler heuristic
        raise HTTPException(status_code=404, detail="Model not found for this video. Not enough history yet.")
    
    try:
        with open(model_path, "rb") as f:
            m = pickle.load(f)
        
        # Create future dataframe
        future = m.make_future_dataframe(periods=req.days)
        forecast = m.predict(future)
        
        # Filter for future dates only
        last_date = m.history['ds'].max()
        future_forecast = forecast[forecast['ds'] > last_date]
        
        
        results = []
        for _, row in future_forecast.iterrows():
            results.append({
                "date": row['ds'].strftime('%Y-%m-%d'),
                "predicted_views": int(row['yhat']),
                "lower_bound": int(row['yhat_lower']),
                "upper_bound": int(row['yhat_upper'])
            })

        # Run Alert Check (Async in prod, sync here for MVP)
        from alert_engine import AlertEngine
        alert_engine = AlertEngine()
        alert = alert_engine.check_for_drops(req.video_id, future_forecast)
        if alert:
            alert_engine.save_alert(req.video_id, alert)
            
        return {"video_id": req.video_id, "forecast": results, "alert": alert}
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
