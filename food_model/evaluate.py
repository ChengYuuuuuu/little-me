from __future__ import annotations
import argparse,csv,json,time,os
from pathlib import Path
import matplotlib;matplotlib.use("Agg")
import matplotlib.pyplot as plt,numpy as np,torch,psutil
from sklearn.metrics import r2_score
from torch.utils.data import DataLoader
from .data import Nutrition5kRGB,table
from .model import NutriConsistNetV2,OUTPUTS

def main():
    p=argparse.ArgumentParser();p.add_argument("--data",type=Path,default=Path("data/nutrition5k"));p.add_argument("--checkpoint",type=Path,required=True);p.add_argument("--means",type=Path,required=True);p.add_argument("--name",default="model");p.add_argument("--device",default="cpu");p.add_argument("--output",type=Path,default=Path("outputs/nutriconsistnet_eval"));args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    device=torch.device(args.device);frame=table(args.data,"test");dataset=Nutrition5kRGB(frame);loader=DataLoader(dataset,batch_size=16);model=NutriConsistNetV2(np.load(args.means));state=torch.load(args.checkpoint,map_location="cpu",weights_only=True);state=state.get("model",state);model.load_state_dict(state);model.to(device).eval();actual=[];predicted=[];latencies=[];process=psutil.Process(os.getpid());peak=process.memory_info().rss
    with torch.inference_mode():
        for image,target,_ in loader:prediction=model(image.to(device));actual.extend(target.numpy());predicted.extend(prediction.cpu().numpy());peak=max(peak,process.memory_info().rss)
        for index in range(min(20,len(dataset))):
            image,_,_=dataset[index];start=time.perf_counter();model(image.unsqueeze(0).to(device));torch.cuda.synchronize() if device.type=="cuda" else None;latencies.append((time.perf_counter()-start)*1000)
    actual=np.asarray(actual);predicted=np.asarray(predicted);np.savez_compressed(args.output/f"predictions_{args.name}.npz",actual=actual,predicted=predicted);error=np.abs(predicted-actual);metrics={"name":args.name,"samples":len(actual),"mae":dict(zip(OUTPUTS,error.mean(0).tolist())),"rmse_calories":float(np.sqrt(np.mean((predicted[:,0]-actual[:,0])**2))),"normalized_mae_calories":float(error[:,0].mean()/actual[:,0].mean()),"r2":dict(zip(OUTPUTS,[r2_score(actual[:,i],predicted[:,i]) for i in range(5)])),"inference_latency_ms_mean":float(np.mean(latencies)),"latency_device":str(device),"latency_samples":len(latencies),"model_size_bytes":args.checkpoint.stat().st_size,"process_peak_rss_bytes":peak,"mean_calorie_baseline_mae":float(np.abs(actual[:,0]-actual[:,0].mean()).mean())};(args.output/f"metrics_{args.name}.json").write_text(json.dumps(metrics,indent=2));comparison=args.output/"model_comparison.csv";row={"name":args.name,"samples":len(actual),"calorie_mae":metrics["mae"]["calories"],"calorie_rmse":metrics["rmse_calories"],"calorie_nmae":metrics["normalized_mae_calories"],"mass_mae":metrics["mae"]["mass"],"fat_mae":metrics["mae"]["fat"],"carb_mae":metrics["mae"]["carbohydrates"],"protein_mae":metrics["mae"]["protein"],"calorie_r2":metrics["r2"]["calories"],"latency_ms":metrics["inference_latency_ms_mean"],"latency_device":str(device),"model_size_bytes":metrics["model_size_bytes"],"peak_memory_bytes":peak};exists=comparison.exists();handle=comparison.open("a",newline="");writer=csv.DictWriter(handle,fieldnames=row);writer.writeheader() if not exists else None;writer.writerow(row);handle.close()
    plt.scatter(actual[:,0],predicted[:,0],s=10);plt.xlabel("Actual kcal");plt.ylabel("Predicted kcal");plt.savefig(args.output/"calorie_scatter.png",dpi=160);plt.close();plt.hist(predicted[:,0]-actual[:,0],bins=30);plt.xlabel("Calorie error (kcal)");plt.savefig(args.output/"calorie_error.png",dpi=160);plt.close();print(json.dumps(metrics,indent=2))
if __name__=="__main__":main()
