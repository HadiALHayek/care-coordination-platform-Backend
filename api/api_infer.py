import io
import time

import torch
import torch.nn as nn
from torchvision import models, transforms
from PIL import Image

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse, HTMLResponse

CKPT_PATH = r"C:\New folder (2)\api\best_mammo_effb0_SAFE.pt"
THRESHOLD = 0.475
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

model = models.efficientnet_b0(weights=None)
model.classifier[1] = nn.Linear(model.classifier[1].in_features, 2)

ckpt = torch.load(CKPT_PATH, map_location=DEVICE, weights_only=True)
model.load_state_dict(ckpt["model"])
model.to(DEVICE)
model.eval()

tf = transforms.Compose([transforms.ToTensor()])

def preprocess(img: Image.Image) -> torch.Tensor:
    g = img.convert("L")
    x = tf(g).repeat(3, 1, 1)
    return x.unsqueeze(0)

def infer(img: Image.Image) -> dict:
    x = preprocess(img).to(DEVICE)
    with torch.no_grad():
        logits = model(x)
        prob = torch.softmax(logits, dim=1)[0, 1].item()

    pred = int(prob >= THRESHOLD)
    return {
        "ok": True,
        "threshold": THRESHOLD,
        "prob_malignant": round(prob, 6),
        "has_disease": bool(pred),
        "disease_label": "malignant" if pred == 1 else "benign",
        "pred_class": pred,
    }

app = FastAPI(title="Mammo Classification API")

@app.get("/health")
def health():
    return {"ok": True, "device": DEVICE, "threshold": THRESHOLD}

@app.post("/predict")
async def predict(file: UploadFile = File(...)):
    t0 = time.time()

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid image file")

    out = infer(img)
    out["filename"] = file.filename
    out["ms"] = int((time.time() - t0) * 1000)
    return JSONResponse(out)

@app.get("/", response_class=HTMLResponse)
def home():
    return """
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8"/>
      <title>Mammo Upload Test</title>
      <style>
        body{font-family:Arial;max-width:720px;margin:40px auto;padding:0 16px;}
        .card{padding:16px;border:1px solid #ddd;border-radius:12px;}
        button{padding:10px 14px;cursor:pointer;}
        pre{background:#111;color:#0f0;padding:12px;border-radius:10px;overflow:auto;}
      </style>
    </head>
    <body>
      <h2>Mammo Classification (Upload)</h2>
      <div class="card">
        <form action="/web_predict" method="post" enctype="multipart/form-data">
          <input type="file" name="file" accept="image/*" required />
          <button type="submit">Upload & Predict</button>
        </form>
      </div>
      <p>JSON API endpoint: <code>POST /predict</code></p>
      <p>Swagger docs: <code>/docs</code></p>
    </body>
    </html>
    """

@app.post("/web_predict", response_class=HTMLResponse)
async def web_predict(file: UploadFile = File(...)):
    t0 = time.time()
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid image file")

    out = infer(img)
    out["filename"] = file.filename
    out["ms"] = int((time.time() - t0) * 1000)

    return f"""
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8"/>
      <title>Result</title>
      <style>
        body{{font-family:Arial;max-width:720px;margin:40px auto;padding:0 16px;}}
        .card{{padding:16px;border:1px solid #ddd;border-radius:12px;}}
        pre{{background:#111;color:#0f0;padding:12px;border-radius:10px;overflow:auto;}}
        a{{text-decoration:none;}}
      </style>
    </head>
    <body>
      <h2>Prediction Result</h2>
      <div class="card">
        <p><b>Has disease:</b> {out["has_disease"]}</p>
        <p><b>Label:</b> {out["disease_label"]}</p>
        <p><b>Prob malignant:</b> {out["prob_malignant"]}</p>
        <p><b>Threshold:</b> {out["threshold"]}</p>
        <p><b>File:</b> {out["filename"]}</p>
        <p><b>Time (ms):</b> {out["ms"]}</p>
        <h3>Raw JSON</h3>
        <pre>{out}</pre>
      </div>
      <p style="margin-top:14px;"><a href="/">⬅ Upload another image</a></p>
    </body>
    </html>
    """
