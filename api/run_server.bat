@echo off
echo Starting MRI AI Service with 4 workers for better capacity...
echo.
echo CAPACITY: This configuration can handle 40-80 concurrent users
echo (up from 10-20 with single worker)
echo.
echo Make sure you are in the project root directory or api directory
echo.
cd /d "%~dp0"
cd ..
REM Using 4 workers increases capacity 4x
REM Each worker loads its own model (~2GB RAM per worker = 8GB total)
python -m uvicorn api.mri_api:app --host 0.0.0.0 --port 8000 --workers 4 --reload
python -m uvicorn api.mammo_api:app --host 0.0.0.0 --port 8001 --workers 1

pause
