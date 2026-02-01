# api/ai_mammo_service.py
import logging
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

MAMMO_AI_BASE_URL = "http://127.0.0.1:8002"   # ✅ FastAPI port
MAMMO_AI_PREDICT_URL = f"{MAMMO_AI_BASE_URL}/predict"
MAMMO_AI_HEALTH_URL  = f"{MAMMO_AI_BASE_URL}/health"

TIMEOUT_SECONDS = 300

_session = None

class AIServiceError(RuntimeError):
    pass

def get_session():
    global _session
    if _session is None:
        s = requests.Session()
        retry = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST"],
        )
        adapter = HTTPAdapter(pool_connections=20, pool_maxsize=40, max_retries=retry)
        s.mount("http://", adapter)
        s.mount("https://", adapter)
        _session = s
    return _session

def check_mammo_service_health():
    try:
        r = get_session().get(MAMMO_AI_HEALTH_URL, timeout=5)
        if r.status_code == 200:
            return True, "Mammo AI service is running"
        return False, f"Mammo AI returned {r.status_code}"
    except requests.exceptions.ConnectionError:
        return False, "Cannot connect to Mammo AI service"
    except requests.exceptions.Timeout:
        return False, "Mammo AI health check timed out"
    except Exception as e:
        return False, f"Health check error: {e}"

def analyze_mammo_scan(file_obj, filename="image.png"):
    try:
        if hasattr(file_obj, "seek"):
            file_obj.seek(0)

        files = {"file": (filename, file_obj, "application/octet-stream")}
        r = get_session().post(MAMMO_AI_PREDICT_URL, files=files, timeout=TIMEOUT_SECONDS)

    except requests.exceptions.Timeout as e:
        raise TimeoutError("Mammo AI service timed out") from e
    except requests.exceptions.ConnectionError as e:
        raise ConnectionError("Mammo AI service unavailable") from e
    except requests.exceptions.RequestException as e:
        raise AIServiceError(f"Request failed: {e}") from e

    if r.status_code != 200:
        raise AIServiceError(f"Mammo AI error {r.status_code}: {r.text}")

    try:
        return r.json()
    except Exception as e:
        raise AIServiceError("Mammo AI returned invalid JSON") from e
