from __future__ import annotations
import argparse,csv,json,random,urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from pathlib import Path
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import Dataset
from .model import image_transform

BASE="https://storage.googleapis.com/nutrition5k_dataset/nutrition5k_dataset"
FILES=("metadata/dish_metadata_cafe1.csv","metadata/dish_metadata_cafe2.csv","dish_ids/splits/rgb_train_ids.txt","dish_ids/splits/rgb_test_ids.txt")
TARGETS=("total_calories","total_mass","total_fat","total_carb","total_protein")
def fetch(url,path):
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():urllib.request.urlretrieve(url,path)
def prepare(root:Path,limit_train=0,limit_test=0):
    for relative in FILES:fetch(f"{BASE}/{relative}",root/relative)
    for split,limit in (("train",limit_train),("test",limit_test)):
        all_ids=(root/f"dish_ids/splits/rgb_{split}_ids.txt").read_text().splitlines()
        if limit<0:
            def one(dish):
                try:fetch(f"{BASE}/imagery/realsense_overhead/{dish}/rgb.png",root/f"imagery/realsense_overhead/{dish}/rgb.png")
                except HTTPError as exc:
                    if exc.code!=404:raise
            with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(one,all_ids))
            continue
        wanted=max(0,limit);downloaded=0
        for dish in all_ids:
            if downloaded>=wanted:break
            try:fetch(f"{BASE}/imagery/realsense_overhead/{dish}/rgb.png",root/f"imagery/realsense_overhead/{dish}/rgb.png");downloaded+=1
            except HTTPError as exc:
                if exc.code!=404:raise
def table(root:Path,split:str,validation_fraction=.1,seed=71003):
    frames=[pd.read_csv(root/f"metadata/dish_metadata_cafe{i}.csv",header=None,usecols=range(6)) for i in (1,2)];frame=pd.concat(frames,ignore_index=True);frame.columns=["dish_id",*TARGETS];ids=set((root/f"dish_ids/splits/rgb_{'test' if split=='test' else 'train'}_ids.txt").read_text().splitlines());frame=frame[frame.dish_id.isin(ids)].copy()
    frame["image"]=frame.dish_id.map(lambda x:root/f"imagery/realsense_overhead/{x}/rgb.png");frame=frame[frame.image.map(Path.exists)]
    if split in {"train","validation"}:
        rng=random.Random(seed);all_ids=sorted(frame.dish_id);rng.shuffle(all_ids);cut=max(1,round(len(all_ids)*validation_fraction));chosen=set(all_ids[:cut] if split=="validation" else all_ids[cut:]);frame=frame[frame.dish_id.isin(chosen)]
    return frame.reset_index(drop=True)
class Nutrition5kRGB(Dataset):
    def __init__(self,frame,train=False):self.frame=frame;self.transform=image_transform(train)
    def __len__(self):return len(self.frame)
    def __getitem__(self,index):
        row=self.frame.iloc[index];image=self.transform(Image.open(row.image).convert("RGB"));target=torch.tensor([float(row[x]) for x in TARGETS]);return image,target,row.dish_id
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--root",type=Path,default=Path("data/nutrition5k"));parser.add_argument("--limit-train",type=int,default=0);parser.add_argument("--limit-test",type=int,default=0);args=parser.parse_args();prepare(args.root,args.limit_train,args.limit_test)
if __name__=="__main__":main()
