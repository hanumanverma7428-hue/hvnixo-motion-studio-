import json, shutil, subprocess
from pathlib import Path
from hvnixo.engine.project import validate_project

QUALITY = {"draft":"28", "1080p":"20", "4k":"19"}
EFFECTS = {
 "vintage":"eq=saturation=0.72:contrast=1.08:brightness=0.02",
 "black_white":"hue=s=0", "cinematic":"eq=contrast=1.12:saturation=0.88:brightness=-0.02",
 "warm":"colorbalance=rs=0.06:gs=0.02:bs=-0.04",
 "cool":"colorbalance=rs=-0.04:gs=0.01:bs=0.06",
 "documentary":"eq=contrast=1.08:saturation=0.82", "soft":"gblur=sigma=0.7",
 "sharpen":"unsharp=5:5:0.8:3:3:0.0", "film_grain":"noise=alls=8:allf=t"
}
def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode: raise RuntimeError((p.stderr or p.stdout)[-5000:])
    return p
def render_project(project_path, output_override=None, quality="1080p", overwrite=False):
    pp = Path(project_path).resolve()
    project = json.loads(pp.read_text(encoding="utf-8"))
    errors = validate_project(project)
    if errors: raise ValueError("\n".join(errors))
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("FFmpeg and FFprobe must be installed and on PATH.")
    if quality not in QUALITY: raise ValueError("Unknown quality.")
    base, settings, clips = pp.parent, project["settings"], project["clips"]
    out = Path(output_override) if output_override else Path(project.get("output",{}).get("filename","final.mp4"))
    if not out.is_absolute(): out = base / out
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and not overwrite: raise FileExistsError(f"{out} exists; use --overwrite.")
    cmd, durations = ["ffmpeg","-hide_banner","-y"], []
    for c in clips:
        src = (base / c["source"]).resolve()
        if not src.exists(): raise FileNotFoundError(src)
        dur = float(c["duration"]); durations.append(dur)
        if src.suffix.lower() in (".png",".jpg",".jpeg",".webp",".bmp"):
            cmd += ["-loop","1","-t",str(dur),"-i",str(src)]
        else: cmd += ["-i",str(src)]
    audios = project.get("audio", [])
    for a in audios:
        src = (base / a["source"]).resolve()
        if not src.exists(): raise FileNotFoundError(src)
        cmd += ["-i",str(src)]
    w,h,fps = settings["width"],settings["height"],settings["fps"]
    graph=[]
    for i,c in enumerate(clips):
        start=float(c.get("start",0)); dur=durations[i]
        vf=[f"scale={w}:{h}:force_original_aspect_ratio=increase",f"crop={w}:{h}",f"fps={fps}","setsar=1"]
        for e in c.get("effects",[]):
            if e not in EFFECTS: raise ValueError(f"Unsupported effect: {e}")
            vf.append(EFFECTS[e])
        anim=c.get("animation",{}).get("type","none")
        if anim=="zoom_in": vf.append(f"zoompan=z='min(zoom+0.0015,1.18)':d=1:s={w}x{h}:fps={fps}")
        elif anim=="zoom_out": vf.append(f"zoompan=z='if(eq(on,1),1.18,max(zoom-0.0015,1.0))':d=1:s={w}x{h}:fps={fps}")
        elif anim=="shake": vf.append("crop=iw-12:ih-12:x='6+4*sin(25*t)':y='6+4*cos(23*t)'")
        elif anim in ("pan_left","pan_right"):
            direction="1" if anim=="pan_left" else "-1"
            vf.append(f"crop=iw-120:ih:x='60+50*sin(2*PI*t/{max(dur,0.1)})*{direction}':y=0")
        elif anim!="none": raise ValueError(f"Unsupported animation: {anim}")
        graph.append(f"[{i}:v]trim=start={start}:duration={dur},setpts=PTS-STARTPTS,{','.join(vf)},format=yuv420p[v{i}]")
    current="v0"; elapsed=durations[0]
    for i in range(1,len(clips)):
        tr=clips[i].get("transition",{"type":"fade","duration":0})
        td=float(tr.get("duration",0)); typ=tr.get("type","fade"); label=f"vx{i}"
        if td>0:
            if td>=min(durations[i],elapsed): raise ValueError("Transition too long for adjacent clips.")
            graph.append(f"[{current}][v{i}]xfade=transition={typ}:duration={td}:offset={elapsed-td}[{label}]")
            elapsed += durations[i]-td
        else:
            graph.append(f"[{current}][v{i}]concat=n=2:v=1:a=0[{label}]"); elapsed += durations[i]
        current=label
    al=[]
    for j,a in enumerate(audios):
        idx=len(clips)+j; delay=int(float(a.get("start",0))*1000); vol=float(a.get("volume",1))
        graph.append(f"[{idx}:a]aresample=48000,volume={vol},adelay={delay}|{delay}[a{j}]"); al.append(f"[a{j}]")
    if al: graph.append("".join(al)+f"amix=inputs={len(al)}:duration=longest:dropout_transition=2,alimiter=limit=0.95[aout]")
    if project.get("captions"):
        cap=(base/project["captions"]).resolve()
        if not cap.exists(): raise FileNotFoundError(cap)
        escaped=str(cap).replace("\\","\\\\").replace(":","\\:").replace("'","\\'")
        graph.append(f"[{current}]subtitles='{escaped}'[vfinal]"); current="vfinal"
    cmd += ["-filter_complex",";".join(graph),"-map",f"[{current}]"]
    if al: cmd += ["-map","[aout]","-c:a","aac","-b:a","192k"]
    else: cmd += ["-an"]
    cmd += ["-c:v","libx264","-preset","medium","-crf",QUALITY[quality],"-pix_fmt","yuv420p","-movflags","+faststart","-t",str(elapsed),str(out)]
    run(cmd)
    return {"status":"completed","output":str(out),"duration_seconds":round(elapsed,2),
            "clips":len(clips),"audio_tracks":len(audios),"quality":quality}
