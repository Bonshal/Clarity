# Clairity: YouTube Predictive Visibility Platform

Clairity is a predictive analytics platform for YouTube creators. It uses machine learning to forecast future video performance (views, impressions) and provides actionable alerts to prevent visibility decay.

## Project Structure (Planned)

- **/apps/web**: Next.js frontend dashboard.
- **/apps/api**: Node.js/FastAPI API Gateway.
- **/services/ingestion**: Python workers for YouTube Data API.
- **/services/ml**: Machine Learning training and inference engine.
- **/packages**: Shared libraries and types.

## Getting Started

### Prerequisites
- Node.js 18+
- Python 3.10+
- Docker & Docker Compose

### Setup

1. **Clone the repository**
   ```bash
   git clone <repo-url>
   cd clairity
   ```

2. **Start Infrastructure (DB, Redis)**
   ```bash
   docker-compose up -d
   ```

3. **Install Dependencies**
   ```bash
   npm install
   # Python setup
   cd services/ingestion && pip install -r requirements.txt
   cd services/ml && pip install -r requirements.txt
   ```

4. **Run Ingestion (Manual Test)**
   ```bash
   python services/ingestion/worker.py
   ```

5. **Train Models**
   ```bash
   python services/ml/train.py
   ```

6. **Start Frontend**
   ```bash
   cd apps/web
   npm run dev
   ```

## Documentation
- [Implementation Blueprint](./project_blueprint.md) - Detailed technical architecture and step-by-step plan.
