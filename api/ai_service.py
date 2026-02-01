"""
AI Service Integration Module

This module handles communication between the Django backend and the FastAPI AI service.
It provides connection pooling, retry logic, and error handling for reliable service communication.

CAPACITY NOTES:
- Connection pooling: 10 connection pools, max 20 connections per pool
- Retry strategy: 3 retries with exponential backoff
- Timeout: 5 minutes (300 seconds) for MRI analysis
- Current capacity: 10-20 concurrent requests to AI service (limited by pool size)

PERFORMANCE OPTIMIZATIONS:
- Connection pooling reuses TCP connections (faster than creating new connections)
- Retry logic handles transient failures automatically
- Session reuse avoids overhead of creating new sessions per request

ARCHITECTURE:
- Singleton session pattern: One session instance shared across all requests
- HTTPAdapter with connection pooling and retry strategy
- Graceful error handling with specific exception types
"""

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import logging

logger = logging.getLogger(__name__)

# AI Service Configuration
AI_SERVICE_URL = "http://localhost:8000/analyze"  # change if docker
AI_SERVICE_HEALTH_URL = "http://localhost:8000/"  # health check endpoint
AI_SERVICE_TIMEOUT = 300  # 5 minutes timeout for MRI analysis (model inference can be slow)

# Singleton session with connection pooling and retry strategy
# This session is reused across all requests for better performance
_session = None
def get_session():
    """
    Get or create a requests session with connection pooling and retry logic.
    
    This function implements a singleton pattern to reuse a single session
    across all requests. This significantly improves performance by:
    1. Reusing TCP connections (avoiding connection overhead)
    2. Sharing connection pools across requests
    3. Implementing automatic retry logic for transient failures
    
    CONNECTION POOLING:
    - pool_connections=10: Number of connection pools to cache (one per host)
    - pool_maxsize=20: Maximum connections per pool
    - Capacity: Can handle 10-20 concurrent requests efficiently
    - Beyond this, new connections are created (slower but still works)
    
    RETRY STRATEGY:
    - total=3: Maximum 3 retry attempts
    - backoff_factor=1: Exponential backoff (1s, 2s, 4s delays)
    - Retries on: 429 (rate limit), 500 (server error), 502 (bad gateway),
                  503 (service unavailable), 504 (gateway timeout)
    
    Returns:
        requests.Session: Configured session with pooling and retry logic
    """
    global _session
    if _session is None:
        _session = requests.Session()
        
        # Configure retry strategy for handling transient failures
        # This automatically retries failed requests with exponential backoff
        retry_strategy = Retry(
            total=3,  # Total number of retries (initial attempt + 3 retries = 4 total attempts)
            backoff_factor=1,  # Wait 1, 2, 4 seconds between retries (exponential backoff)
            status_forcelist=[429, 500, 502, 503, 504],  # Retry on these HTTP status codes
            allowed_methods=["GET", "POST"],  # Only retry on GET and POST (safe to retry)
        )
        
        # Mount HTTP adapter with connection pooling and retry strategy
        # This adapter handles all HTTP/HTTPS requests through the session
        # INCREASED CAPACITY: pool_connections=20, pool_maxsize=40 (was 10/20)
        # This allows handling 20-40 concurrent requests to AI service
        adapter = HTTPAdapter(
            max_retries=retry_strategy,
            pool_connections=20,  # Number of connection pools to cache (one per unique host)
            pool_maxsize=40,  # Maximum number of connections to save in each pool
        )
        
        # Mount adapter for both HTTP and HTTPS protocols
        _session.mount("http://", adapter)
        _session.mount("https://", adapter)
    
    return _session

def check_ai_service_health():
    """
    Check if the AI service is running and accessible.
    
    This is a lightweight health check that verifies the AI service is responding.
    Uses the shared session with connection pooling for efficient checking.
    
    PERFORMANCE: Uses connection pooling, so repeated health checks are fast.
    Timeout is set to 5 seconds to fail fast if service is down.
    
    Returns:
        tuple: (is_healthy: bool, message: str)
            - is_healthy: True if service is accessible and returns 200
            - message: Human-readable status message
    """
    try:
        session = get_session()
        response = session.get(AI_SERVICE_HEALTH_URL, timeout=5)
        if response.status_code == 200:
            return True, "AI service is running"
        else:
            return False, f"AI service returned status {response.status_code}"
    except requests.exceptions.ConnectionError:
        return False, "Cannot connect to AI service. Please ensure it's running at http://localhost:8000"
    except requests.exceptions.Timeout:
        return False, "AI service health check timed out"
    except Exception as e:
        return False, f"Error checking AI service: {str(e)}"

def analyze_mri_scan(image_file):
    """
    Call the AI service to analyze an MRI scan.
    
    This function sends the MRI image to the FastAPI AI service for analysis.
    The AI service performs deep learning inference to segment brain regions.
    
    CAPACITY NOTES:
    - Uses connection pooling for efficient request handling
    - Timeout: 5 minutes (300 seconds) - model inference can be slow
    - Current capacity: 10-20 concurrent analyses (limited by AI service workers)
    - Requests beyond capacity will queue or timeout
    
    PERFORMANCE:
    - Connection pooling reuses TCP connections (faster)
    - Retry logic handles transient failures automatically
    - File is streamed efficiently (not loaded entirely into memory)
    
    ERROR HANDLING:
    - ConnectionError: AI service is not reachable (not running, network issue)
    - TimeoutError: Analysis took longer than 5 minutes
    - RuntimeError: AI service returned an error status code
    
    Args:
        image_file: File-like object containing the MRI image (must support seek/read)
        
    Returns:
        dict: Complete AI analysis report with segmentation results and metrics
        
    Raises:
        ConnectionError: If the AI service is not reachable
        TimeoutError: If the AI service takes too long to respond (>5 minutes)
        RuntimeError: If the AI service returns an error status code
    """
    try:
        # Reset file pointer to beginning (in case it was read before)
        # This ensures the entire file is sent, not just remaining bytes
        if hasattr(image_file, 'seek'):
            image_file.seek(0)
        
        # Use shared session with connection pooling for better performance
        # The session reuses TCP connections, making requests faster
        session = get_session()
        response = session.post(
            AI_SERVICE_URL,
            files={"file": image_file},
            timeout=AI_SERVICE_TIMEOUT  # 5 minute timeout for model inference
        )

        if response.status_code != 200:
            error_msg = f"AI service returned status {response.status_code}: {response.text}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        return response.json()
        
    except requests.exceptions.ConnectionError as e:
        error_msg = (
            f"Cannot connect to AI service at {AI_SERVICE_URL}. "
            "Please ensure the AI service is running."
        )
        logger.error(f"{error_msg} Error: {str(e)}")
        raise ConnectionError(error_msg) from e
        
    except requests.exceptions.Timeout as e:
        error_msg = (
            f"AI service timeout after {AI_SERVICE_TIMEOUT} seconds. "
            "The analysis is taking longer than expected. Please try again or check the AI service."
        )
        logger.error(f"{error_msg} Error: {str(e)}")
        raise TimeoutError(error_msg) from e
        
    except requests.exceptions.RequestException as e:
        error_msg = f"Error communicating with AI service: {str(e)}"
        logger.error(error_msg)
        raise RuntimeError(error_msg) from e
        
    except Exception as e:
        error_msg = f"Unexpected error calling AI service: {str(e)}"
        logger.error(error_msg)
        raise RuntimeError(error_msg) from e
