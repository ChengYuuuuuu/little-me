from __future__ import annotations
import argparse,json,random
from pathlib import Path
import numpy as np,torch
import matplotlib.pyplot as plt
from torch.utils.data import DataLoader
from .data import Nutrition5kRGB,table
from .model import NutriConsistNetV2,reference_loss

def main():
    p=argparse.ArgumentParser();p.add_argument("--data",type=Path,default=Path("data/nutrition5k"));p.add_argument("--output",type=Path,default=Path("models/nutriconsistnet/local"));p.add_argument("--epochs",type=int,default=30);p.add_argument("--batch-size",type=int,default=8);p.add_argument("--lr",type=float,default=1e-4);p.add_argument("--seed",type=int,default=71003);p.add_argument("--resume",type=Path);p.add_argument("--frozen-backbone",action="store_true");args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    random.seed(args.seed);np.random.seed(args.seed);torch.manual_seed(args.seed);device=torch.device("cuda" if torch.cuda.is_available() else "cpu")
    train_frame=table(args.data,"train",seed=args.seed);validation_frame=table(args.data,"validation",seed=args.seed);means=train_frame[["total_calories","total_mass","total_fat","total_carb","total_protein"]].mean().to_numpy(np.float32);np.save(args.output/"train_means.npy",means)
    model=NutriConsistNetV2(means,imagenet_weights=True).to(device)
    if args.frozen_backbone:
        for parameter in model.backbone.parameters():parameter.requires_grad=False
    optimizer=torch.optim.AdamW((x for x in model.parameters() if x.requires_grad),lr=args.lr,weight_decay=1e-4);start=0;history=[]
    if args.resume:
        saved=torch.load(args.resume,map_location=device,weights_only=False);model.load_state_dict(saved["model"]);optimizer.load_state_dict(saved["optimizer"]);start=saved["epoch"]+1;history=saved["history"]
    loaders={"train":DataLoader(Nutrition5kRGB(train_frame,True),args.batch_size,shuffle=True,num_workers=2),"validation":DataLoader(Nutrition5kRGB(validation_frame),args.batch_size,num_workers=2)}
    config={**vars(args),"data":str(args.data),"output":str(args.output),"resume":str(args.resume) if args.resume else None,"device":str(device),"adaptation":"mass/density loss coefficients unavailable; configurable reconstruction"};(args.output/"config.json").write_text(json.dumps(config,indent=2))
    best=float("inf")
    for epoch in range(start,args.epochs):
        record={"epoch":epoch}
        for phase,loader in loaders.items():
            model.train(phase=="train");total=count=0
            for images,targets,_ in loader:
                images,targets=images.to(device),targets.to(device);optimizer.zero_grad(set_to_none=True)
                with torch.set_grad_enabled(phase=="train"):loss,_=reference_loss(model,images,targets)
                if phase=="train":loss.backward();optimizer.step()
                total+=loss.item()*len(images);count+=len(images)
            record[f"{phase}_loss"]=total/max(1,count)
        history.append(record);payload={"model":model.state_dict(),"optimizer":optimizer.state_dict(),"epoch":epoch,"history":history,"config":config};torch.save(payload,args.output/"last.pt")
        if record["validation_loss"]<best:best=record["validation_loss"];torch.save(payload,args.output/"best.pt")
        (args.output/"loss_history.json").write_text(json.dumps(history,indent=2));plt.plot([x["train_loss"] for x in history],label="train");plt.plot([x["validation_loss"] for x in history],label="validation");plt.xlabel("Epoch");plt.ylabel("Loss");plt.legend();plt.tight_layout();plt.savefig(args.output/"loss_curves.png",dpi=160);plt.close();print(record,flush=True)
if __name__=="__main__":main()
