"""
Vision pipeline module.
Shared AI engine components for Smart Attendance and Security.
"""

from .detector import FaceDetector
from .recognizer import FaceRecognizer
from .tracker import SimpleTracker
from .pipeline import VisionPipeline, vision_pipeline