# Third-Party Licenses & Commercial Compliance (`LICENSES.md`)

This project (**IntelliTraffic AI**) is structured to avoid copyleft (GPL/AGPL) dependencies in the application runtime and AI pipeline. All core components, model architectures, weights, datasets, and frontend libraries are documented independently below.

---

## 1. AI Model, Weights, and Training Dataset Verification

| Component | Version / Tag | License | Source URL | Commercial-Use Status |
| :--- | :--- | :--- | :--- | :--- |
| **Megvii YOLOX Architecture & Inference Logic** | `0.1.1rc0` / `main` | **Apache-2.0** | https://github.com/Megvii-BaseDetection/YOLOX | **Permitted** (Apache-2.0 allows commercial modification & closed-source deployment) |
| **YOLOX-Tiny ONNX Weights** (`yolox_tiny.onnx`) | `0.1.1rc0` | **Apache-2.0** (distributed under Megvii YOLOX release; trained on COCO) | https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0 | **Permitted with dataset provenance note** (see below) |
| **YOLOX-Nano ONNX Weights** (`yolox_nano.onnx`) | `0.1.1rc0` | **Apache-2.0** (distributed under Megvii YOLOX release; trained on COCO) | https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0 | **Permitted with dataset provenance note** (see below) |
| **COCO Training Dataset** | COCO 2017 | Annotations: **CC BY 4.0**; Images: **Flickr Terms of Use** (mixed owner licenses) | https://cocodataset.org/#termsofuse | **Grey area for strict enterprise IP review** — see note below |

### Important Note on Pretrained COCO Weights vs. Repository License
- A repository's source code license (**Apache-2.0** for `Megvii-BaseDetection/YOLOX`) does **not** automatically clear the underlying training dataset images.
- While COCO annotations are **CC BY 4.0** (commercial use permitted with attribution), the underlying COCO images originate from Flickr and retain individual copyright/Creative Commons terms, some of which include Non-Commercial (NC) flags.
- **Mitigation:** IntelliTraffic AI isolates all object detection behind `detection/services/base.py` (`BaseDetector`). For strict commercial redistribution without COCO-trained weights, swap in a custom ONNX model trained on proprietary or commercially cleared datasets (e.g., Open Images / internal dashcam/traffic datasets) without changing tracking, counting, or Django code.
- Ultralytics (`YOLOv8` / `YOLO11` / AGPL-3.0) is **explicitly excluded**.

---

## 2. Backend & Computer Vision Python Dependencies

| Package | Version | License | Source URL | Commercial-Use Status |
| :--- | :--- | :--- | :--- | :--- |
| **Django** | `5.2.7` | **BSD-3-Clause** | https://www.djangoproject.com/ | **Permitted** |
| **ONNX Runtime** (`onnxruntime`) | `1.24.2` | **MIT** | https://onnxruntime.ai/ | **Permitted** |
| **OpenCV Python** (`opencv-python`) | `4.12.0.88` | **Apache-2.0** (bindings); bundles **FFmpeg (LGPL v2.1+)** and other third-party libraries (see `cv2/LICENSE-3RD-PARTY.txt`) | https://github.com/opencv/opencv-python | **Permitted** (ensure compliance with bundled LGPL v2.1+ notices if redistributing binary wheels) |
| **NumPy** | `2.2.6` | **BSD-3-Clause** (bundles OpenBLAS BSD-3-Clause) | https://numpy.org/ | **Permitted** |
| **Pillow** | `13.0.0` | **MIT-CMU** | https://python-pillow.org/ | **Permitted** |
| **python-dotenv** | `1.2.4` | **BSD-3-Clause** | https://github.com/theskumar/python-dotenv | **Permitted** |
| **Waitress** | `3.0.2` | **ZPL 2.1** | https://github.com/Pylons/waitress | **Permitted** |
| **WhiteNoise** | `6.12.0` | **MIT** | https://whitenoise.readthedocs.io/ | **Permitted** |

---

## 3. Frontend Libraries

| Library | Version | License | Source URL | Commercial-Use Status |
| :--- | :--- | :--- | :--- | :--- |
| **Bootstrap 5** | `5.3.3` | **MIT** | https://getbootstrap.com/ | **Permitted** |
| **Bootstrap Icons** | `1.11.3` | **MIT** | https://icons.getbootstrap.com/ | **Permitted** |
| **Chart.js** | `4.4.3` | **MIT** | https://www.chartjs.org/ | **Permitted** |

---

## 4. Sample Test Video Assets (`sample_data/`)

| Asset | Source | Purpose |
| :--- | :--- | :--- |
| `car-detection.mp4` | https://github.com/intel-iot-devkit/sample-videos | Sample verification clip (Apache-2.0 repo) |
| `road_traffic_sample.mp4` | https://github.com/Kalebu/Real-time-Vehicle-Dection-Python | Road traffic sample used for multi-vehicle tracking/line-crossing tests |
