"""Quick diagnostic: try loading the InsightFace buffalo_s model and report any exception."""
import os
import sys
import traceback

os.environ.setdefault("INSIGHTFACE_MODEL_NAME", "buffalo_s")
os.environ.setdefault("INSIGHTFACE_HOME", r"C:\Users\Manasa\.insightface")
os.environ.setdefault("ONNX_PROVIDER", "CPUExecutionProvider")

sys.path.insert(0, "")

print(f"INSIGHTFACE_HOME = {os.environ.get('INSIGHTFACE_HOME')}")
print(f"INSIGHTFACE_MODEL_NAME = {os.environ.get('INSIGHTFACE_MODEL_NAME')}")
print(f"ONNX_PROVIDER = {os.environ.get('ONNX_PROVIDER')}")

# Check insightface import
try:
    import insightface
    from insightface.app import FaceAnalysis
    print(f"\ninsightface version: {insightface.__version__}")
except ImportError as e:
    print(f"\nERROR: insightface not installed: {e}")
    sys.exit(1)

# Check ONNX Runtime
try:
    import onnxruntime as ort
    print(f"onnxruntime version: {ort.__version__}")
    print(f"Available providers: {ort.get_available_providers()}")
except ImportError as e:
    print(f"ERROR: onnxruntime not installed: {e}")

# Try loading model via ModelRegistry
print("\n--- Attempting ModelRegistry.get() ---")
try:
    from backend.app.vision.model_registry import ModelRegistry
    reg = ModelRegistry.instance()
    reg.reset()
    app = reg.get()
    print(f"SUCCESS: app loaded = {app}")
    print(f"load_count = {reg.load_count}")

    # Quick inference test
    import numpy as np
    blank = (import_numpy := __import__("numpy")).zeros((480, 640, 3), dtype=np.uint8)
    faces = app.get(blank)
    print(f"Inference on blank frame: {len(faces)} faces (expected 0)")

except Exception as exc:
    print(f"EXCEPTION type={type(exc).__name__}")
    print(f"EXCEPTION repr={repr(exc)}")
    print(f"EXCEPTION str='{str(exc)}'")
    traceback.print_exc()
