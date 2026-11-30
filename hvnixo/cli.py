import argparse,json
from pathlib import Path
from hvnixo.engine.project import new_project,validate_project,apply_preset
from hvnixo.engine.presets import list_presets,load_preset
from hvnixo.engine.renderer import render_project
def main():
 p=argparse.ArgumentParser(prog="hvnixo"); s=p.add_subparsers(dest="cmd",required=True)
 s.add_parser("doctor")
 i=s.add_parser("init"); i.add_argument("name"); i.add_argument("--output",default=".")
 v=s.add_parser("validate"); v.add_argument("project")
 s.add_parser("presets")
 a=s.add_parser("apply-preset"); a.add_argument("project"); a.add_argument("preset")
 r=s.add_parser("render"); r.add_argument("project"); r.add_argument("--output"); r.add_argument("--quality",choices=["draft","1080p","4k"],default="1080p"); r.add_argument("--overwrite",action="store_true")
 x=p.parse_args()
 if x.cmd=="doctor":
  import shutil
  for b in ("ffmpeg","ffprobe"): print(f"{b}: {shutil.which(b) or 'NOT FOUND'}")
  return 0 if shutil.which("ffmpeg") and shutil.which("ffprobe") else 2
 if x.cmd=="init":
  d=Path(x.output)/x.name; d.mkdir(parents=True,exist_ok=True); (d/"media").mkdir(exist_ok=True)
  (d/"project.json").write_text(json.dumps(new_project(x.name),indent=2)); print(d.resolve()); return 0
 if x.cmd=="validate":
  es=validate_project(json.loads(Path(x.project).read_text())); print("\\n".join(es) if es else "Project is valid."); return 1 if es else 0
 if x.cmd=="presets":
  [print(f"{q['id']}: {q['description']}") for q in list_presets()]; return 0
 if x.cmd=="apply-preset":
  f=Path(x.project); d=json.loads(f.read_text()); f.write_text(json.dumps(apply_preset(d,load_preset(x.preset)),indent=2)); print("Preset applied."); return 0
 if x.cmd=="render": print(json.dumps(render_project(x.project,x.output,x.quality,x.overwrite),indent=2)); return 0
if __name__=="__main__": raise SystemExit(main())
