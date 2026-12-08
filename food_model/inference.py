from __future__ import annotations
import io,time
from pathlib import Path
import numpy as np
import torch
from PIL import Image
from .model import NutriConsistNetV2,OUTPUTS,image_transform

ROOT=Path(__file__).resolve().parents[1];REFERENCE=ROOT/"models"/"nutriconsistnet"/"reference"
class Predictor:
    def __init__(self,checkpoint=REFERENCE/"nutriconsistnet_v2.pt",means_path=REFERENCE/"train_means.npy",device=None):
        self.device=torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"));means=np.load(means_path)
        self.model=NutriConsistNetV2(means);state=torch.load(checkpoint,map_location="cpu",weights_only=True);self.model.load_state_dict(state,strict=True);self.model.to(self.device).eval();self.transform=image_transform(False);self.checkpoint=Path(checkpoint)
    @torch.inference_mode()
    def predict(self,data:bytes):
        image=Image.open(io.BytesIO(data)).convert("RGB");tensor=self.transform(image).unsqueeze(0).to(self.device);start=time.perf_counter();values=self.model(tensor)[0].clamp_min(0).cpu().numpy();latency=(time.perf_counter()-start)*1000
        result={key:float(value) for key,value in zip(OUTPUTS,values)}
        result.update({"latency_ms":latency,"device":str(self.device),"checkpoint":self.checkpoint.name,"uncertainty_note":"Point estimate; the published checkpoint provides no calibrated uncertainty."})
        return result
