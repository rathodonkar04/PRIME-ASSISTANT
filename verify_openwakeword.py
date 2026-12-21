import sys
from importlib.metadata import version

import numpy as np
import onnxruntime as ort
import openwakeword
import sounddevice as sd


print("=== PRIME OpenWakeWord Environment Check ===")
print()

print("Python version:")
print(sys.version)
print()

print("Python executable:")
print(sys.executable)
print()

print("OpenWakeWord version:")
print(version("openwakeword"))
print()

print("OpenWakeWord location:")
print(openwakeword.__file__)
print()

print("ONNX Runtime version:")
print(ort.__version__)
print()

print("NumPy version:")
print(np.__version__)
print()

print("SoundDevice version:")
print(sd.__version__)
print()

print("Environment check completed successfully.")