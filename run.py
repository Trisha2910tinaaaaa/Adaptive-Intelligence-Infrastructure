"""Entry point: `python run.py` (development) or `flask --app run run`."""
import os

from app import create_app

app = create_app(os.getenv("FLASK_ENV_NAME", "development"))

if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5001")))
