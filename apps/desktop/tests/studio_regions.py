"""Measure raw mismatches in fixed regions, without masking pixels."""
from pathlib import Path
import json
from PIL import Image

folder=Path(__file__).resolve().parents[1]/"src-tauri/target/studio-010-release"
regions={}
rows=json.loads((folder/"audit.json").read_text(encoding="utf8"))
for row in rows:
    i=row["page"]
    bounds=row["layout"]["source"]
    with Image.open(folder/f"diff{i}.png") as diff:
        assert diff.width==1440 and diff.height==900
        def mismatches(rect):
            x,y,w,h,*_=rect
            block=diff.crop((x,y,x+w,y+h))
            return block.width*block.height-block.histogram()[0]
        regions[i]={key:mismatches(rect) for key,rect in bounds.items() if rect}
        assert sum(regions[i][key] for key in (":scope > header",".frame","footer"))==row["pixels"]
for region in [":scope > header",".side",".frame","footer"]:
    print(region, "identical",sum(r.get(region)==0 for r in regions.values()),"of",sum(region in r for r in regions.values()))
print("Full difference",sum(r["pixels"] for r in rows),"of",65*1440*900)
(folder/"regions.json").write_text(json.dumps(regions,indent=1),encoding="utf8")

