"""Downloads the real AI models into the models/ folder. Run once."""
import os,urllib.request,zipfile,sys

os.makedirs("models",exist_ok=True)
mp_path="models/face_landmarker.task"
vosk_dir="models/vosk-model-small-en-us-0.15"

if not os.path.exists(mp_path):
    print("Downloading MediaPipe Face Landmarker...")
    urllib.request.urlretrieve(
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task",
        mp_path)

if not os.path.isdir(vosk_dir):
    zpath="models/vosk.zip"
    print("Downloading Vosk English model (~40 MB)...")
    urllib.request.urlretrieve(
        "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
        zpath)
    with zipfile.ZipFile(zpath) as z:
        z.extractall("models")
    os.remove(zpath)

assert os.path.exists(mp_path), "MediaPipe model download failed"
assert os.path.isdir(vosk_dir), "Vosk model download failed"
print("AI models are ready in the models folder.")
