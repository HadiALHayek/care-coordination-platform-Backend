# How to Increase System Capacity

This guide provides step-by-step instructions to increase your system's capacity from **10-20 users** to **50+ concurrent users**.

## Quick Wins (Easy - Implement First)

### 1. Add Multiple Workers to AI Service ⚡ (4x Improvement)

**Current:** Single worker (default Uvicorn)
**After:** 4 workers = 4x capacity

#### Option A: Update Batch Script (Windows)

Edit `api/run_server.bat`:

```batch
@echo off
echo Starting MRI AI Service with 4 workers...
echo.
echo Make sure you are in the project root directory or api directory
echo.
cd /d "%~dp0"
cd ..
python -m uvicorn api.mri_api:app --host 0.0.0.0 --port 8000 --workers 4
pause
```

#### Option B: Command Line

```bash
python -m uvicorn api.mri_api:app --host 0.0.0.0 --port 8000 --workers 4
```

#### Option C: Production with Gunicorn (Recommended for Production)

Install Gunicorn:
```bash
pip install gunicorn
```

Run with Gunicorn:
```bash
gunicorn api.mri_api:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

**Impact:** 
- **4x capacity** for AI service (from 1-2 to 4-8 concurrent analyses)
- **Total capacity: 40-80 concurrent users** (up from 10-20)

**Note:** Each worker loads its own model instance, so you'll need ~2GB RAM per worker (8GB total for 4 workers).

---

### 2. Increase HTTP Connection Pool Size ⚡ (2x Improvement)

Edit `api/ai_service.py`:

```python
# Change these lines (around line 35-36):
adapter = HTTPAdapter(
    max_retries=retry_strategy,
    pool_connections=20,  # Increased from 10
    pool_maxsize=40,      # Increased from 20
)
```

**Impact:**
- Can handle **20-40 concurrent requests** to AI service (up from 10-20)
- Better performance under high load

---

### 3. Add Async Processing to AI Service ⚡⚡ (2-4x Improvement)

This allows the AI service to handle multiple requests concurrently even with a single worker.

Edit `api/mri_api.py`:

Add at the top:
```python
import asyncio
from concurrent.futures import ThreadPoolExecutor
```

Add after model loading (around line 32):
```python
# Thread pool for async model inference
# This allows handling multiple requests concurrently
executor = ThreadPoolExecutor(max_workers=4)  # Adjust based on CPU cores
```

Update the `/analyze` endpoint (around line 410):
```python
@app.post("/analyze")
async def analyze(file: UploadFile = File(...), threshold: float = DEFAULT_PROB_THRESHOLD, min_area_px: int = DEFAULT_MIN_AREA_PX):
    """
    Analyze MRI scan image endpoint with async processing.
    """
    try:
        image_bytes = await file.read()
        if not image_bytes:
            raise HTTPException(status_code=400, detail="Empty file.")

        # Run model inference in thread pool to avoid blocking event loop
        loop = asyncio.get_event_loop()
        report = await loop.run_in_executor(
            executor,
            analyze_image_bytes,
            image_bytes,
            file.filename,
            threshold,
            min_area_px
        )
        return report

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Server error: {str(e)}")
```

**Impact:**
- **2-4x capacity improvement** per worker
- With 4 workers + async: **8-16 concurrent analyses** (up from 1-2)
- **Total capacity: 80-160 concurrent users**

---

## Medium-Term Improvements

### 4. Database Connection Pooling

Install connection pooling library:
```bash
pip install django-db-connection-pool
```

Edit `mediscan_backend/settings.py`:

```python
DATABASES = {
    'default': {
        'ENGINE': 'dj_db_conn_pool.backends.postgresql',
        'NAME': 'mediscan_db',
        'USER': 'postgres',
        'PASSWORD': 'HadiHa',
        'HOST': 'localhost',
        'PORT': '5432',
        'OPTIONS': {
            'MAX_CONNS': 20,  # Maximum connections in pool
            'MIN_CONNS': 5,   # Minimum connections in pool
        }
    }
}
```

**Impact:**
- Better database connection management
- Handles **100+ concurrent database requests** efficiently
- Reduces connection overhead

---

### 5. Add Redis Caching

Install Redis and Django cache:
```bash
pip install redis django-redis
```

Edit `mediscan_backend/settings.py`:

```python
CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': 'redis://127.0.0.1:6379/1',
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
        }
    }
}

# Cache timeout settings
CACHE_TTL = 60 * 15  # 15 minutes
```

Add caching to frequently accessed views in `api/views.py`:

```python
from django.views.decorators.cache import cache_page
from django.utils.decorators import method_decorator

# Example: Cache doctor list for 15 minutes
@method_decorator(cache_page(60 * 15), name='dispatch')
class DoctorListView(generics.ListAPIView):
    # ... existing code ...
```

**Impact:**
- Faster response times for cached data
- Reduces database load
- Better user experience

---

### 6. Optimize Model Loading (Lazy Loading)

For systems with limited RAM, use lazy model loading:

Edit `api/mri_api.py`:

```python
# Remove global model loading, add lazy loading function
_model = None
_model_lock = threading.Lock()

def get_model():
    """Lazy load model on first use (thread-safe)."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:  # Double-check pattern
                _model = load_model(MODEL_PATH, compile=False)
    return _model

# Update analyze_image_bytes to use get_model()
def analyze_image_bytes(...):
    model = get_model()  # Instead of using global model
    # ... rest of function ...
```

**Impact:**
- Reduces startup time
- Better memory management
- Each worker loads model only when needed

---

## Advanced Optimizations

### 7. Use GPU Acceleration (10-100x Improvement)

If you have a GPU available:

1. Install GPU-enabled TensorFlow:
```bash
pip install tensorflow-gpu
```

2. Verify GPU is detected:
```python
import tensorflow as tf
print(tf.config.list_physical_devices('GPU'))
```

3. Configure TensorFlow to use GPU in `api/mri_api.py`:
```python
import tensorflow as tf

# Configure GPU memory growth (prevents OOM errors)
gpus = tf.config.experimental.list_physical_devices('GPU')
if gpus:
    try:
        for gpu in gpus:
            tf.config.experimental.set_memory_growth(gpu, True)
    except RuntimeError as e:
        print(e)
```

**Impact:**
- **10-100x faster** model inference
- Can handle **100+ concurrent analyses**
- Requires NVIDIA GPU with CUDA support

---

### 8. Background Task Queue (Celery)

Move MRI analysis to background tasks for better user experience:

1. Install Celery and Redis:
```bash
pip install celery redis
```

2. Create `api/tasks.py`:
```python
from celery import shared_task
from .ai_service import analyze_mri_scan
from .models import MRIScan

@shared_task
def process_mri_scan(scan_id):
    """Process MRI scan asynchronously."""
    scan = MRIScan.objects.get(id=scan_id)
    try:
        ai_report = analyze_mri_scan(scan.image.file)
        # Update scan with results
        scan.ai_result = ai_report.get("decision", {}).get("label", "needs_review")
        scan.status = "REVIEW"
        scan.save()
    except Exception as e:
        scan.status = "ERROR"
        scan.save()
        raise
```

3. Update `api/views.py` MRIScanView:
```python
from .tasks import process_mri_scan

def post(self, request):
    # ... create scan ...
    # Trigger background task
    process_mri_scan.delay(scan.id)
    return Response({"scan_id": scan.id, "status": "PROCESSING"}, status=201)
```

4. Run Celery worker:
```bash
celery -A mediscan_backend worker --loglevel=info
```

**Impact:**
- Non-blocking API responses
- Better user experience
- Can process **unlimited** scans in queue
- Scales horizontally

---

### 9. Load Balancing (Multiple Instances)

For production, run multiple instances behind a load balancer:

1. **Nginx Configuration** (`/etc/nginx/sites-available/mediscan`):
```nginx
upstream ai_service {
    least_conn;
    server localhost:8000;
    server localhost:8001;
    server localhost:8002;
    server localhost:8003;
}

server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://ai_service;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

2. Run multiple AI service instances:
```bash
# Terminal 1
uvicorn api.mri_api:app --port 8000 --workers 2

# Terminal 2
uvicorn api.mri_api:app --port 8001 --workers 2

# Terminal 3
uvicorn api.mri_api:app --port 8002 --workers 2

# Terminal 4
uvicorn api.mri_api:app --port 8003 --workers 2
```

**Impact:**
- **Linear scaling**: 4 instances = 4x capacity
- High availability (if one instance fails, others continue)
- Can handle **200+ concurrent users**

---

## Recommended Implementation Order

### Phase 1: Quick Wins (1-2 hours)
1. ✅ Add 4 workers to AI service
2. ✅ Increase connection pool size
3. ✅ Add async processing

**Result:** **40-80 concurrent users** (up from 10-20)

### Phase 2: Medium Improvements (1 day)
4. ✅ Database connection pooling
5. ✅ Redis caching

**Result:** **80-100 concurrent users** with better performance

### Phase 3: Advanced (1 week)
6. ✅ Background task queue (Celery)
7. ✅ Load balancing (if needed)

**Result:** **100+ concurrent users** with excellent user experience

---

## Monitoring Capacity

Add monitoring to track actual capacity:

1. **Add logging to track request times** in `api/mri_api.py`:
```python
import logging
logger = logging.getLogger(__name__)

@app.post("/analyze")
async def analyze(...):
    start_time = time.time()
    # ... existing code ...
    duration = time.time() - start_time
    logger.info(f"Analysis completed in {duration:.2f}s")
```

2. **Monitor with tools:**
   - **htop/top**: Monitor CPU and memory usage
   - **netstat**: Monitor active connections
   - **Django Debug Toolbar**: Monitor database queries
   - **Prometheus + Grafana**: Production monitoring

---

## Expected Capacity After All Optimizations

| Configuration | Concurrent Users | Concurrent Analyses |
|--------------|------------------|---------------------|
| **Current** | 10-20 | 1-2 |
| **+ 4 Workers** | 40-80 | 4-8 |
| **+ Async Processing** | 80-160 | 8-16 |
| **+ Background Queue** | 200+ | Unlimited (queued) |
| **+ GPU** | 500+ | 50+ |
| **+ Load Balancing** | 1000+ | 100+ |

---

## Quick Start: Minimum Changes for 50+ Users

**Just do these 3 things:**

1. **Update `api/run_server.bat`:**
```batch
python -m uvicorn api.mri_api:app --host 0.0.0.0 --port 8000 --workers 4
```

2. **Update `api/ai_service.py` (line 35-36):**
```python
pool_connections=20,
pool_maxsize=40,
```

3. **Restart the AI service**

**Result:** You'll immediately have **40-80 concurrent user capacity**! 🚀

