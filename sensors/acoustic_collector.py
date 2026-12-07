"""Local prompted-recording and human-confirmed acoustic annotation GUI."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import wave

from sensors.acoustic_annotation import Annotation, MAIN_CLASSES, save_annotation, suggest_event
from sensors.pcm_receiver import DEFAULT_DATA, play, record

def utc_now(): return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

class Collector(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Digital Bonsai — Controlled Acoustic Pilot")
        self.geometry("920x720")
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.current = None
        self.stop_event = threading.Event()
        self.paused = False
        self.vars = {name: tk.StringVar(value=value) for name, value in {
            "port":"", "batch":"B01", "sample":"001", "class":"C01", "subclass":"Cough",
            "distance":"0.5", "background":"quiet room", "duration":"5", "event_start":"0",
            "event_end":"0", "notes":""}.items()}
        self.status = tk.StringVar(value="Ready — raw recording is OFF")
        self.progress = tk.StringVar(value="Batch progress: 0 accepted")
        self.accepted = 0
        self._build()

    def _build(self):
        root = ttk.Frame(self, padding=18); root.pack(fill="both", expand=True)
        ttk.Label(root, text="Controlled Acoustic Pilot", font=("Segoe UI", 18, "bold")).grid(row=0,column=0,columnspan=4,sticky="w")
        fields = (("Serial port (blank = auto)","port"),("Batch","batch"),("Sample ID","sample"),
                  ("Distance (m)","distance"),("Background","background"),("Duration (s)","duration"))
        for i,(label,key) in enumerate(fields, 1):
            ttk.Label(root,text=label).grid(row=i,column=0,sticky="w",pady=3)
            ttk.Entry(root,textvariable=self.vars[key]).grid(row=i,column=1,sticky="ew",pady=3)
        ttk.Label(root,text="Main class").grid(row=1,column=2,sticky="w")
        classes=ttk.Combobox(root,textvariable=self.vars["class"],values=list(MAIN_CLASSES),state="readonly")
        classes.grid(row=1,column=3,sticky="ew"); classes.bind("<<ComboboxSelected>>",self._class_changed)
        ttk.Label(root,text="Subclass").grid(row=2,column=2,sticky="w")
        self.subclasses=ttk.Combobox(root,textvariable=self.vars["subclass"],values=MAIN_CLASSES["C01"][1],state="readonly")
        self.subclasses.grid(row=2,column=3,sticky="ew")
        ttk.Label(root,text="Event start (s)").grid(row=3,column=2,sticky="w"); ttk.Entry(root,textvariable=self.vars["event_start"]).grid(row=3,column=3,sticky="ew")
        ttk.Label(root,text="Event end (s)").grid(row=4,column=2,sticky="w"); ttk.Entry(root,textvariable=self.vars["event_end"]).grid(row=4,column=3,sticky="ew")
        ttk.Label(root,text="Notes").grid(row=5,column=2,sticky="w"); ttk.Entry(root,textvariable=self.vars["notes"]).grid(row=5,column=3,sticky="ew")
        controls=ttk.Frame(root); controls.grid(row=8,column=0,columnspan=4,sticky="ew",pady=14)
        for text,cmd in (("Start recording",self.start),("Stop recording",self.stop),("Playback",self.playback),("Accept",self.accept),
                         ("Retry",self.retry),("Invalid sample",self.invalid),("Accept & Next",self.accept_next),
                         ("Pause / Resume",self.pause)):
            ttk.Button(controls,text=text,command=cmd).pack(side="left",pad=4)
        ttk.Label(root,textvariable=self.status,font=("Segoe UI",12,"bold")).grid(row=9,column=0,columnspan=4,sticky="w")
        ttk.Label(root,textvariable=self.progress).grid(row=10,column=0,columnspan=4,sticky="w")
        self.canvas=tk.Canvas(root,height=230,bg="#07111f",highlightthickness=0); self.canvas.grid(row=11,column=0,columnspan=4,sticky="nsew",pady=12)
        ttk.Label(root,text="Candidate event boundaries are suggestions only; Accept is the human confirmation step.").grid(row=12,column=0,columnspan=4,sticky="w")
        root.columnconfigure(1,weight=1); root.columnconfigure(3,weight=1); root.rowconfigure(11,weight=1)

    def _class_changed(self, _=None):
        values=MAIN_CLASSES[self.vars["class"].get()][1]; self.subclasses["values"]=values; self.vars["subclass"].set(values[0])

    def start(self):
        if self.paused: return
        try: duration=float(self.vars["duration"].get())
        except ValueError: messagebox.showerror("Invalid duration","Enter duration in seconds"); return
        self.status.set("Countdown: 3 (visual only)")
        self.stop_event.clear()
        def countdown(n=3):
            if n: self.status.set(f"Countdown: {n}"); self.after(1000,lambda:countdown(n-1))
            else:
                self.status.set("RECORDING — explicit PCM mode active")
                threading.Thread(target=self._record,args=(duration,),daemon=True).start()
        countdown()

    def _record(self,duration):
        batch=self.vars["batch"].get(); sample=self.vars["sample"].get(); cls=self.vars["class"].get()
        rid=f"{batch}_{cls}_{sample}"
        try:
            info=record(self.vars["port"].get() or None,duration=duration,batch_id=batch,recording_id=rid,stop_event=self.stop_event)
            self.current=info
            start,end=suggest_event(Path(info["recording_path"])); rate=info["sample_rate"]
            self.after(0,lambda:self._ready(start/rate,end/rate))
        except Exception as exc:
            self.after(0,lambda:messagebox.showerror("Recording failed",str(exc)))
            self.after(0,lambda:self.status.set("Recording stopped with error"))

    def _ready(self,start,end):
        self.vars["event_start"].set(f"{start:.3f}"); self.vars["event_end"].set(f"{end:.3f}")
        self.status.set("Recorded — playback, adjust boundaries, then accept")
        self._waveform()

    def _waveform(self):
        self.canvas.delete("all")
        if not self.current:return
        import numpy as np
        with wave.open(self.current["recording_path"],"rb") as w: data=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2")
        if not len(data):return
        width=max(1,self.canvas.winfo_width()); height=max(1,self.canvas.winfo_height()); step=max(1,len(data)//width)
        points=[]
        for x,y in enumerate(data[::step][:width]): points.extend((x,height/2-(float(y)/32768)*(height*.45)))
        if len(points)>=4:self.canvas.create_line(*points,fill="#50d7ff")

    def playback(self):
        if self.current: threading.Thread(target=play,args=(Path(self.current["recording_path"]),),daemon=True).start()

    def stop(self):
        self.stop_event.set(); self.status.set("Stopping recording…")

    def accept(self,valid=True):
        if not self.current: return
        rate=self.current["sample_rate"]; start=float(self.vars["event_start"].get()); end=float(self.vars["event_end"].get())
        annotation=Annotation(self.vars["sample"].get(),self.vars["batch"].get(),self.current["recording_id"],
            self.vars["class"].get(),self.vars["subclass"].get(),self.current["recording_path"],
            self.current["start_utc"],self.current["end_utc"],round(start*rate),round(end*rate),start,end,
            float(self.vars["distance"].get()),self.vars["background"].get(),self.current["device_id"],
            bool(valid and self.current["valid"]),"human_confirmed" if valid else "invalid",self.vars["notes"].get())
        save_annotation(DEFAULT_DATA/"labels"/f"{self.current['recording_id']}.json",annotation)
        self.accepted+=1; self.progress.set(f"Batch progress: {self.accepted} accepted/reviewed"); self.status.set("Saved")

    def accept_next(self): self.accept(); self.vars["sample"].set(f"{int(self.vars['sample'].get())+1:03d}"); self.current=None
    def retry(self): self.current=None; self.start()
    def invalid(self): self.accept(False)
    def pause(self): self.paused=not self.paused; self.status.set("Paused" if self.paused else "Ready — raw recording is OFF")

if __name__ == "__main__": Collector().mainloop()
