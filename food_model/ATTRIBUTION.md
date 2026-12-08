# Attribution and reproduction scope

- NutriConsistNet V2 weights and training means: `arunapb/nutriconsistnet`
  on Hugging Face. The model card documents ResNet-50, 320 px ImageNet
  preprocessing, mass/density factorisation, and the Atwater penalty. It does
  not publish the referenced model class or training notebook.
- Nutrition5k metadata, official RGB split IDs, and selected overhead RGB
  images: Google Research Nutrition5k, CC BY 4.0.
- Dataset paper: Thames et al., *Nutrition5k: Towards Automatic Nutritional
  Understanding of Generic Food*, CVPR 2021.
- ResNet-50 initialization: torchvision `IMAGENET1K_V2` weights.

The reference forward pass was reconstructed from checkpoint tensor names and
shapes, then checked against all 507 available official test RGB images. Local
training is explicitly an adapted reproduction because exact V2 loss weights,
optimizer schedule, augmentations, and training source are not public.
