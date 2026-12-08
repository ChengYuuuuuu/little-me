"""Real-time PC inference for the ESP32 PCM stream; raw audio is not persisted."""
from __future__ import annotations

import argparse, json, queue, socket, sys, threading, time, uuid, urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.acoustic_analysis import segment_states, window_features
from sensors.pcm_protocol import AUDIO, START, STOP, STATUS, DIAGNOSTIC, PacketParser, unpack_metadata, unpack_status
from sensors.serial_receiver import choose_port

DEFAULT_MODEL=ROOT/"models"/"acoustic"/"trained_model.joblib"

def utc_now(): return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")

class AcousticClassifier:
    def __init__(self,model_path=DEFAULT_MODEL,smoothing=3):
        self.package=joblib.load(model_path); self.model=self.package["model"]
        self.history=deque(maxlen=max(1,smoothing)); self.last_feature_ms=0.; self.last_inference_ms=0.

    def predict_pcm(self,samples:np.ndarray,rate=16000,quality=None)->dict:
        if rate!=self.package["sample_rate"]: raise ValueError(f"expected {self.package['sample_rate']} Hz, got {rate}")
        needed=round(self.package["window_seconds"]*rate)
        if len(samples)!=needed: raise ValueError(f"expected {needed} samples, got {len(samples)}")
        x=np.asarray(samples,dtype=np.float64)
        if np.issubdtype(np.asarray(samples).dtype,np.integer): x=x/32768.0
        x=x-float(np.mean(x))
        t=time.perf_counter(); record={"x":x,"rate":rate,"main":"live","sub":"live","path":Path("live.wav")}; row=window_features(record,self.package["window_seconds"],self.package["window_seconds"])[0]; self.last_feature_ms=(time.perf_counter()-t)*1000
        order=self.package["feature_order"]; med=self.package["feature_medians"]
        values=np.array([[row[c] if np.isfinite(row[c]) else med[c] for c in order]],dtype=float)
        t=time.perf_counter(); raw=self.model.predict_proba(values)[0]; self.last_inference_ms=(time.perf_counter()-t)*1000
        aligned={c:0.0 for c in self.package["class_mapping"]}
        for cls,score in zip(self.model.classes_,raw): aligned[str(cls)]=float(score)
        self.history.append(aligned); smooth={c:float(np.mean([h[c] for h in self.history])) for c in aligned}
        winner=max(smooth,key=smooth.get); confidence=smooth[winner]
        rms=float(np.sqrt(np.mean(x*x))); peak=float(np.max(np.abs(x)))
        activity="no_activity" if rms<1e-5 else "activity"
        rejected=activity=="no_activity"
        event_intensity=float(row["peak_count"])/self.package["window_seconds"]
        return {"timestamp_utc":utc_now(),"predicted_class":"Unknown / No activity" if rejected else self.package["class_mapping"][winner],
                "predicted_class_id":None if rejected else winner,"confidence":confidence,"class_scores":{self.package["class_mapping"][c]:v for c,v in smooth.items()},
                "activity_state":activity if rejected else "classified_activity","rms":rms,"peak":peak,"intensity":event_intensity,"event_rate":event_intensity,
                "data_quality":quality or {"status":"unknown"},"feature_extraction_latency_ms":self.last_feature_ms,"inference_latency_ms":self.last_inference_ms,
                "end_to_end_latency_ms":self.last_feature_ms+self.last_inference_ms,"model_version":self.package["model_version"],
                "confidence_note":"uncalibrated model score; Unknown threshold is provisional"}

class PCMWindowBuffer:
    def __init__(self,rate=16000,window_seconds=2,stride_seconds=1,max_seconds=4):
        self.rate=rate; self.window=round(rate*window_seconds); self.stride=round(rate*stride_seconds); self.maximum=round(rate*max_seconds); self.data=np.empty(0,dtype=np.int16); self.since=0
    def add(self,samples):
        y=np.asarray(samples,dtype=np.int16); self.data=np.r_[self.data,y]
        if len(self.data)>self.maximum: self.data=self.data[-self.maximum:]
        out=[]
        while len(self.data)>=self.window and (not out and self.since==0 or self.since>=self.stride):
            out.append(self.data[-self.window:].copy()); self.since=0
        self.since+=len(y); return out
    def reset(self): self.data=np.empty(0,dtype=np.int16); self.since=0

def emit_udp(result,host,port):
    if not host:return
    payload=json.dumps(result,separators=(",",":")).encode(); sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); sock.sendto(payload,(host,port)); sock.close()

class ActivityPublisher:
    """Non-blocking, latest-result-wins HTTP publisher for the renderer."""
    def __init__(self,api_base=None):
        self.url=f"{api_base.rstrip('/')}/api/v1/activity/current" if api_base else None
        self.pending=queue.Queue(maxsize=1)
        if self.url: threading.Thread(target=self._run,daemon=True,name="activity-http-publisher").start()
    def publish(self,result):
        if not self.url:return
        try:self.pending.put_nowait(result)
        except queue.Full:
            try:self.pending.get_nowait()
            except queue.Empty:pass
            try:self.pending.put_nowait(result)
            except queue.Full:pass
    def _run(self):
        while True:
            result=self.pending.get(); payload=json.dumps(result,separators=(",",":")).encode()
            request=urllib.request.Request(self.url,data=payload,headers={"Content-Type":"application/json"},method="POST")
            try:
                with urllib.request.urlopen(request,timeout=.5) as response: response.read()
            except Exception as exc: print(f"Activity API unavailable: {exc}",file=sys.stderr)

def stream(port=None,baud=115200,model_path=DEFAULT_MODEL,udp_host=None,udp_port=9000,callback=print,api_base=None,diagnostic_callback=None):
    import serial
    classifier=AcousticClassifier(model_path); publisher=ActivityPublisher(api_base); parser=PacketParser(); session_id=uuid.uuid4().int&0xffffffff or 1
    missing=packets=0; expected_seq=None; buffer=PCMWindowBuffer(); selected=choose_port(port)
    with serial.Serial(selected,baud,timeout=.2,write_timeout=1) as serial_port:
        serial_port.reset_input_buffer(); serial_port.write(f"PCM_START {session_id}\n".encode()); serial_port.flush()
        try:
            while True:
                for packet in parser.feed(serial_port.read(4096)):
                    if packet.session_id!=session_id:continue
                    if packet.packet_type==START:
                        meta=unpack_metadata(packet.payload)
                        if meta["sample_rate"]!=16000: raise ValueError(f"unsupported rate {meta['sample_rate']}")
                        expected_seq=packet.sequence+1
                    elif packet.packet_type==DIAGNOSTIC:
                        if expected_seq is not None and packet.sequence!=expected_seq: packets+=(packet.sequence-expected_seq)&0xffffffff
                        expected_seq=packet.sequence+1
                        message=packet.payload.decode("utf-8",errors="replace")
                        if diagnostic_callback:diagnostic_callback(message)
                        else:print("ESP32_DIAG: "+message,file=sys.stderr)
                    elif packet.packet_type==AUDIO:
                        if expected_seq is not None and packet.sequence!=expected_seq: packets+=(packet.sequence-expected_seq)&0xffffffff
                        expected_seq=packet.sequence+1
                        if packet.first_sample>0 and missing==0 and packets: missing=packets*packet.sample_count
                        samples=np.frombuffer(packet.payload,dtype="<i2")
                        for window in buffer.add(samples):
                            quality={"status":"good" if not(packets or parser.corrupt_packets) else "degraded","pcm_connection":"connected","missing_samples":missing,"packet_loss":packets,"corrupt_packets":parser.corrupt_packets}
                            result=classifier.predict_pcm(window,16000,quality)
                            if result["predicted_class"] in {"Typing","Unknown / No activity"}:continue
                            emit_udp(result,udp_host,udp_port);publisher.publish(result);callback(json.dumps(result,ensure_ascii=False))
                    elif packet.packet_type in (STATUS,STOP):
                        status=unpack_status(packet.payload); missing=max(missing,int(status.get("dropped_samples",0)))
        finally:
            try: serial_port.write(b"PCM_STOP\n"); serial_port.flush()
            except Exception: pass

def _legacy_gui(port=None,baud=115200,model_path=DEFAULT_MODEL,udp_host=None,udp_port=9000,api_base=None):
    import tkinter as tk
    from tkinter import ttk
    root=tk.Tk(); root.title("Digital Bonsai — Acoustic inference"); root.geometry("760x620")
    q=queue.Queue(maxsize=8); current=tk.StringVar(value="Connecting…"); status=tk.StringVar(value="PCM: connecting"); rms_text=tk.StringVar(value="RMS: —"); latency=tk.StringVar(value="Latency: —")
    ttk.Label(root,textvariable=current,font=("Segoe UI",22,"bold")).pack(anchor="w",padx=18,pady=(18,12)); ttk.Label(root,textvariable=status).pack(anchor="w",padx=18,pady=18); ttk.Label(root,textvariable=rms_text).pack(anchor="w",padx=18,pady=18); ttk.Label(root,textvariable=latency).pack(anchor="w",padx=18,pady=18)
    scores={name:tk.DoubleVar(value=0) for name in ("Respiratory Sounds","Laughter","Vocal & Musical Sounds")}
    for name,var in scores.items():
        row=ttk.Frame(root); row.pack(fill="x",padx=18,pady=4); ttk.Label(row,text=name,width=26).pack(side="left"); ttk.Progressbar(row,variable=var,maximum=1).pack(side="left",fill="x",expand=True)
    canvas=tk.Canvas(root,height=210,bg="#07111f",highlightthickness=0); canvas.pack(fill="both",expand=True,padx=18,pady=18); timeline=deque(maxlen=80)
    def callback(payload):
        item=json.loads(payload)
        try:q.put_nowait(item)
        except queue.Full:
            try:q.get_nowait()
            except queue.Empty:pass
            try:q.put_nowait(item)
            except queue.Full:pass
    def worker():
        try: stream(port,baud,model_path,udp_host,udp_port,callback,api_base)
        except Exception as exc:q.put({"error":str(exc)})
    threading.Thread(target=worker,daemon=True).start()
    def poll():
        try:
            while True:
                result=q.get_nowait()
                if "error" in result: status.set("PCM error: "+result["error"]); continue
                current.set(result["predicted_class"]); quality=result["data_quality"]; status.set(f"PCM: {quality.get('pcm_connection','—')} | quality: {quality.get('status','—')} | loss: {quality.get('packet_loss',0)} | missing: {quality.get('missing_samples',0)}")
                rms_text.set(f"RMS: {result['rms']:.6f} FS | Peak: {result['peak']:.6f} FS | {result['activity_state']}"); latency.set(f"Feature {result['feature_extraction_latency_ms']:.2f} ms | model {result['inference_latency_ms']:.2f} ms | total {result['end_to_end_latency_ms']:.2f} ms")
                for name,var in scores.items():var.set(result["class_scores"].get(name,0))
                timeline.append((result["predicted_class"],result["confidence"])); canvas.delete("all"); width=max(canvas.winfo_width(),1); height=max(canvas.winfo_height(),1)
                for i,(label,conf) in enumerate(timeline):
                    x=i*width/max(1,timeline.maxlen-1); y=height-conf*height; canvas.create_oval(x-2,y-2,x+2,y+2,fill="#50d7ff",outline="");
                canvas.create_text(8,8,text="Prediction confidence timeline",fill="white",anchor="nw")
        except queue.Empty:pass
        root.after(100,poll)
    poll(); root.mainloop()

def gui(port=None,baud=115200,model_path=DEFAULT_MODEL,udp_host=None,udp_port=9000,api_base=None):
    import tkinter as tk
    from tkinter import ttk
    root=tk.Tk();root.title("Little Me - Acoustic Interface");root.geometry("760x700")
    results=queue.Queue(maxsize=8);diag_queue=queue.Queue(maxsize=50);diagnostics=deque(maxlen=50)
    current=tk.StringVar(value="Connecting...");status=tk.StringVar(value="PCM: connecting");rms_text=tk.StringVar(value="RMS: -");latency=tk.StringVar(value="Latency: -")
    ttk.Label(root,textvariable=current,font=("Segoe UI",22,"bold")).pack(anchor="w",padx=18,pady=(18,12))
    for variable in (status,rms_text,latency):ttk.Label(root,textvariable=variable).pack(anchor="w",padx=18,pady=6)
    scores={name:tk.DoubleVar(value=0) for name in ("Respiratory Sounds","Laughter","Vocal & Musical Sounds")}
    for name,var in scores.items():
        row=ttk.Frame(root);row.pack(fill="x",padx=18,pady=4);ttk.Label(row,text=name,width=26).pack(side="left");ttk.Progressbar(row,variable=var,maximum=1).pack(side="left",fill="x",expand=True)
    panel=ttk.LabelFrame(root,text="ESP32 Diagnostics");panel.pack(fill="both",expand=True,padx=18,pady=18)
    text_box=tk.Text(panel,height=14,wrap="word",state="disabled",font=("Consolas",9));scroll=ttk.Scrollbar(panel,orient="vertical",command=text_box.yview);text_box.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");text_box.pack(side="left",fill="both",expand=True)
    text_box.configure(state="normal");text_box.insert("end","No diagnostic packets received.\n");text_box.configure(state="disabled")
    def put_latest(target,item):
        try:target.put_nowait(item)
        except queue.Full:
            try:target.get_nowait()
            except queue.Empty:pass
            try:target.put_nowait(item)
            except queue.Full:pass
    def classification_callback(payload):put_latest(results,json.loads(payload))
    def diagnostic_callback(message):put_latest(diag_queue,f"{datetime.now().strftime('%H:%M:%S')}  {message}")
    def worker():
        try:stream(port,baud,model_path,udp_host,udp_port,classification_callback,api_base,diagnostic_callback)
        except Exception as exc:put_latest(results,{"error":str(exc)})
    threading.Thread(target=worker,daemon=True).start()
    def poll():
        try:
            while True:
                result=results.get_nowait()
                if "error" in result:status.set("PCM error: "+result["error"]);continue
                current.set(result["predicted_class"]);quality=result["data_quality"]
                status.set(f"PCM: {quality.get('pcm_connection','-')} | quality: {quality.get('status','-')} | loss: {quality.get('packet_loss',0)} | missing: {quality.get('missing_samples',0)}")
                rms_text.set(f"RMS: {result['rms']:.6f} FS | Peak: {result['peak']:.6f} FS | {result['activity_state']}")
                latency.set(f"Feature {result['feature_extraction_latency_ms']:.2f} ms | model {result['inference_latency_ms']:.2f} ms | total {result['end_to_end_latency_ms']:.2f} ms")
                for name,var in scores.items():var.set(result["class_scores"].get(name,0))
        except queue.Empty:pass
        changed=False
        try:
            while True:diagnostics.append(diag_queue.get_nowait());changed=True
        except queue.Empty:pass
        if changed:
            text_box.configure(state="normal");text_box.delete("1.0","end");text_box.insert("end","\n".join(diagnostics)+"\n");text_box.see("end");text_box.configure(state="disabled")
        root.after(100,poll)
    poll();root.mainloop()

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--port"); p.add_argument("--baud",type=int,default=115200); p.add_argument("--model",type=Path,default=DEFAULT_MODEL); p.add_argument("--udp-host"); p.add_argument("--udp-port",type=int,default=9000); p.add_argument("--api-base",help="Backend base URL, e.g. http://127.0.0.1:8000"); p.add_argument("--gui",action="store_true")
    args=p.parse_args()
    try:
        if args.gui: gui(args.port,args.baud,args.model,args.udp_host,args.udp_port,args.api_base)
        else: stream(args.port,args.baud,args.model,args.udp_host,args.udp_port,api_base=args.api_base)
    except KeyboardInterrupt: pass

if __name__=="__main__":main()
