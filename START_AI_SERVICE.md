# How to Run the AI Model Service

This guide explains how to start the MRI AI analysis service.

## Prerequisites

1. **Python 3.8+** installed
2. **Virtual environment activated** (if using one)
3. **All dependencies installed** from `requirements.txt`

## Quick Start

### Option 1: Using the Batch Script (Windows)

1. Navigate to the project root directory (`C:\New folder (2)`)
2. Double-click `api\run_server.bat` OR
3. Run from command line:
   ```cmd
   api\run_server.bat
   ```

### Option 2: Manual Start (Windows/Linux/Mac)

1. **Open a terminal/command prompt**
2. **Navigate to the project root directory:**
   ```bash
   cd "C:\New folder (2)"
   ```
3. **Activate virtual environment** (if using one):

   ```bash
   # Windows
   venv\Scripts\activate

   # Linux/Mac
   source venv/bin/activate
   ```

4. **Start the AI service:**
   ```bash
   python -m uvicorn api.mri_api:app --host 0.0.0.0 --port 8000 --reload
   ```

### Option 3: Run from API Directory

If you're in the `api` directory, you can run:

```bash
python -m uvicorn mri_api:app --host 0.0.0.0 --port 8000 --reload
```

## Verify the Service is Running

Once started, you should see output like:

```
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
INFO:     Started reloader process
INFO:     Started server process
INFO:     Waiting for application startup.
INFO:     Application startup complete.
```

### Test the Health Endpoint

Open your browser or use curl:

```bash
# Browser
http://localhost:8000/

# Command line
curl http://localhost:8000/
```

You should see:

```json
{
  "status": "ok",
  "service": "mri-segmentation",
  "schema_version": "1.2.0"
}
```

## Important Notes

1. **Port 8000**: The service runs on port 8000. Make sure this port is not in use by another application.

2. **Model Loading**: The first time the service starts, it will load the AI model (`unet_brats_binary.keras`). This may take a few seconds.

3. **Output Directory**: The service creates an `outputs/` directory in the project root to save analysis results (overlay images, masks, JSON reports).

4. **Keep Running**: Keep this terminal/command prompt window open while using the Django backend. The Django backend needs this service to be running to analyze MRI scans.

## Troubleshooting

### Port Already in Use

If you get an error that port 8000 is already in use:

- Stop the existing service (Ctrl+C)
- Or change the port in the command: `--port 8001`
- Update `AI_SERVICE_URL` in `api/ai_service.py` to match the new port

### Model Not Found

If you get an error about the model file:

- Ensure `api/models/unet_brats_binary.keras` exists
- Check that you're running from the correct directory

### Import Errors

If you get import errors:

- Make sure all dependencies are installed: `pip install -r requirements.txt`
- Ensure you're using the correct Python environment

## Stopping the Service

Press `Ctrl+C` in the terminal where the service is running.

## Next Steps

Once the AI service is running:

1. Start your Django backend server: `python manage.py runserver`
2. The Django backend will automatically connect to the AI service at `http://localhost:8000`
3. Upload MRI scans through the API and they will be analyzed automatically
