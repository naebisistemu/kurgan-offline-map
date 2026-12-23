import sqlite3, zipfile, os, math, json, shutil
from pathlib import Path
from PIL import Image
SRC=Path("kurgan-region.mbtiles")
ROOT=Path("project")
TILES=ROOT/"tiles"
if TILES.exists(): shutil.rmtree(TILES)
TILES.mkdir(parents=True)
db=sqlite3.connect(f"file:{SRC}?mode=ro",uri=True)
tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if "tiles" not in tables: raise SystemExit("MBTiles: нет таблицы tiles")
meta={}
if "metadata" in tables:
    meta={k:v for k,v in db.execute("SELECT name,value FROM metadata")}
rows=db.execute("SELECT zoom_level,tile_column,tile_row,tile_data FROM tiles")
count=0; minz=99; maxz=0; minlat=90; maxlat=-90; minlon=180; maxlon=-180
formats={}
def lat_y(y,z):
    n=2**z
    return math.degrees(math.atan(math.sinh(math.pi*(1-2*y/n))))
with zipfile.ZipFile("project-map-tiles.zip","w",compression=zipfile.ZIP_STORED,allowZip64=True) as unused:
    pass
for z,x,tms_y,data in rows:
    z=int(z); x=int(x); tms_y=int(tms_y)
    n=2**z
    if not (0<=x<n and 0<=tms_y<n): raise SystemExit(f"Invalid tile coordinate z={z}, x={x}, y={tms_y}")
    y=n-1-tms_y
    if data.startswith(bytes.fromhex("89504e470d0a1a0a")): ext="png"
    elif data.startswith(bytes.fromhex("ffd8ff")): ext="jpg"
    elif data[:4]==b"RIFF" and data[8:12]==b"WEBP": ext="webp"
    else: raise SystemExit(f"Unsupported tile encoding at z/x/y={z}/{x}/{y}; vector PBF or unknown data")
    out=TILES/str(z)/str(x)/(str(y)+"."+ext)
    out.parent.mkdir(parents=True,exist_ok=True); out.write_bytes(data)
    if ext in ("png","jpg","webp"):
        with Image.open(out) as im:
            if im.size!=(256,256): raise SystemExit(f"Unexpected tile dimensions {im.size}: {out}")
            im.verify()
    west=x/n*360-180; east=(x+1)/n*360-180
    north=lat_y(y,z); south=lat_y(y+1,z)
    minlon=min(minlon,west); maxlon=max(maxlon,east)
    minlat=min(minlat,south); maxlat=max(maxlat,north)
    minz=min(minz,z); maxz=max(maxz,z); count+=1
    formats[ext]=formats.get(ext,0)+1
db.close()
if not count: raise SystemExit("MBTiles is empty")
tile_bounds=[minlon,minlat,maxlon,maxlat]
bounds=tile_bounds
if "bounds" in meta:
    try:
        w,s,e,n=map(float,meta["bounds"].split(","))
        if max(w,minlon)<min(e,maxlon) and max(s,minlat)<min(n,maxlat):
            bounds=[max(w,minlon),max(s,minlat),min(e,maxlon),min(n,maxlat)]
    except Exception: pass
center=None
if "center" in meta:
    try:
        lon,lat,*cz=map(float,meta["center"].split(","))
        if bounds[0]<=lon<=bounds[2] and bounds[1]<=lat<=bounds[3]:
            center=[lat,lon]
    except Exception: pass
if center is None: center=[(bounds[1]+bounds[3])/2,(bounds[0]+bounds[2])/2]
zoom=int(round(float(meta.get("minzoom",minz))))
zoom=max(minz,min(maxz,zoom))
# Verify that the metadata center resolves to an actual XYZ tile at the selected zoom.
def xyz_for(lon,lat,z):
    n=2**z
    x=max(0,min(n-1,int((lon+180)/360*n)))
    lat=max(-85.05112878,min(85.05112878,lat))
    y=max(0,min(n-1,int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n)))
    return x,y
cx,cy=xyz_for(center[1],center[0],zoom)
center_tile=next((TILES/str(zoom)/str(cx)/(str(cy)+"."+ext) for ext in ("png","jpg","webp") if (TILES/str(zoom)/str(cx)/(str(cy)+"."+ext)).is_file()),None)
if center_tile is None:
    raise SystemExit(f"Map center {center} does not resolve to an existing raster tile at zoom {zoom} (XYZ {cx}/{cy})")
config={"center":center,"zoom":zoom,"minZoom":minz,"maxZoom":maxz,"bounds":[[bounds[1],bounds[0]],[bounds[3],bounds[2]]],
        "sourceBounds":meta.get("bounds",""),"tileBounds":tile_bounds,"tileCount":count,"formats":formats,
        "scheme":"XYZ (TMS y converted to XYZ)"}
(ROOT/"map-config.js").write_text("window.MAP_CONFIG = "+json.dumps(config,ensure_ascii=False)+";\n",encoding="utf-8")
report={"tile_count":count,"formats":formats,"min_zoom":minz,"max_zoom":maxz,"metadata_bounds":meta.get("bounds"),"tile_bounds":tile_bounds,"center_latlon":center,"leaflet_bounds":config["bounds"]}
Path("map-validation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(report,ensure_ascii=False,indent=2))
