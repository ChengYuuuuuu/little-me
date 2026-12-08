import io
from pathlib import Path
import numpy as np,torch
from PIL import Image
from food_model.inference import Predictor
from food_model.model import NutriConsistNetV2,reference_loss

ROOT=Path(__file__).resolve().parents[1]
def test_reference_checkpoint_loads_strictly_and_infers():
    predictor=Predictor(device="cpu");image=io.BytesIO();Image.new("RGB",(400,300),(120,80,40)).save(image,"JPEG");result=predictor.predict(image.getvalue())
    assert all(np.isfinite(result[key]) and result[key]>=0 for key in ("calories","mass","fat","carbohydrates","protein"))
def test_consistency_loss_is_finite():
    means=np.array([251.68,216.3,12.6,18.94,17.89],dtype=np.float32);model=NutriConsistNetV2(means);images=torch.zeros(1,3,320,320);targets=torch.tensor([means]);loss,parts=reference_loss(model,images,targets);assert torch.isfinite(loss) and set(parts)=={"totals","mass","density","consistency"}
