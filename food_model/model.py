from __future__ import annotations
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from torchvision import models,transforms

OUTPUTS=("calories","mass","fat","carbohydrates","protein")
IMAGE_SIZE=320
IMAGENET_MEAN=(.485,.456,.406);IMAGENET_STD=(.229,.224,.225)

class NutriConsistNetV2(nn.Module):
    """Architecture recovered from the published V2 state_dict.

    The repository does not publish its class/training notebook. Parameter names and
    shapes prove ResNet-50 -> Linear(2048,512) -> mass(1)+density(4). Parameterless
    ReLU/Dropout and positive activations follow the model-card decomposition.
    """
    def __init__(self,means,imagenet_weights=False):
        super().__init__();self.means=np.asarray(means,dtype=np.float32)
        weights=models.ResNet50_Weights.IMAGENET1K_V2 if imagenet_weights else None
        self.backbone=models.resnet50(weights=weights);self.backbone.fc=nn.Identity()
        self.trunk=nn.Sequential(nn.Linear(2048,512),nn.ReLU(),nn.Dropout(.2))
        self.mass_head=nn.Linear(512,1);self.density_head=nn.Linear(512,4)
        with torch.no_grad():
            self.mass_head.bias.fill_(float(self.means[1]))
            # Checkpoint order: energy, protein, fat, carbohydrate.
            density=self.means[[0,4,2,3]]/max(float(self.means[1]),1e-6)
            self.density_head.bias.copy_(torch.as_tensor(np.log(np.expm1(density)),dtype=torch.float32))
    def components(self,x):
        features=self.trunk(self.backbone(x));mass=F.softplus(self.mass_head(features));density=F.softplus(self.density_head(features));return mass,density
    def forward(self,x):
        mass,density=self.components(x);totals=mass*density
        return torch.cat((totals[:,:1],mass,totals[:,2:3],totals[:,3:4],totals[:,1:2]),dim=1)

def image_transform(train=False):
    steps=[transforms.Resize((IMAGE_SIZE,IMAGE_SIZE))]
    if train:steps.extend([transforms.RandomHorizontalFlip(),transforms.ColorJitter(brightness=.1,contrast=.1,saturation=.1)])
    steps.extend([transforms.ToTensor(),transforms.Normalize(IMAGENET_MEAN,IMAGENET_STD)])
    return transforms.Compose(steps)

def reference_loss(model,images,targets,mass_weight=2.,density_weight=1.,consistency_weight=.1):
    """Documented objectives; mass/density weights are configurable reconstruction.

    The publisher discloses lambda_consistency=0.1 but not the exact V2 mass/density
    coefficients or reduction. Those two defaults must therefore be treated as an
    adapted reproduction rather than an exact training-code reproduction.
    """
    pred=model(images);mass,density=model.components(images);means=torch.as_tensor(model.means,device=pred.device)
    totals=F.l1_loss(pred/means,targets/means)
    mass_loss=F.l1_loss(mass[:,0]/means[1],targets[:,1]/means[1])
    target_density=targets[:,[0,4,2,3]]/targets[:,1:].clamp_min(1e-3)[:,:1]
    density_loss=F.l1_loss(density,target_density)
    atwater=(4*pred[:,4]+4*pred[:,3]+9*pred[:,2]);consistency=F.l1_loss(pred[:,0]/means[0],atwater/means[0])
    return totals+mass_weight*mass_loss+density_weight*density_loss+consistency_weight*consistency,{"totals":totals.item(),"mass":mass_loss.item(),"density":density_loss.item(),"consistency":consistency.item()}
