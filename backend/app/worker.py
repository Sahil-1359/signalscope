from celery import Celery

celery_app = Celery("signalscope", broker="redis://localhost:6379/0")

# Optional: Add any tasks here if you want them to be discoverable
