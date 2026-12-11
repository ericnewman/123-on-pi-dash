"""Reconstructed 16 mm sleeve fit prototype. Units mm; +Z rearward, +Y up.
Run: uv run --with cadquery python hardware/mgb-panel/build.py
Rear LCD envelope remains provisional. Supports required beneath mounting pads.
"""
from pathlib import Path
import json
import cadquery as cq
OUT = Path(__file__).parent / 'output'
OUT.mkdir(exist_ok=True)
FLANGE = (151.2, 111.6)
GLASS = (143.83, 91.3)
APERTURE = (144.43, 91.9)
INSERT = (135.4, 92.4)
FRONT_RECESS = .5
MOUNT_Z = FRONT_RECESS + 10.38
RELIEF_DEPTH = 3.5
FLANGE_DEPTH = 5.5
SLEEVE_DEPTH = 16.0
REAR_Z = FLANGE_DEPTH + SLEEVE_DEPTH
HOLES = [(20-GLASS[0]/2+x, GLASS[1]/2-21-y)
         for x in (0,104.37) for y in (0,51.5)]

def rounded(w,h,r,z,depth):
    return (cq.Workplane('XY',origin=(0,0,z)).rect(w,h).extrude(depth)
            .edges('|Z').fillet(r))

def box(w,h,z,d,x=0,y=0):
    return cq.Workplane('XY',origin=(x,y,z)).box(w,h,d,centered=(True,True,False))

outer = rounded(*FLANGE,6,0,FLANGE_DEPTH).faces('<Z').edges().fillet(.8)
face = outer.cut(box(*APERTURE,-1,RELIEF_DEPTH+1))
face = face.cut(box(129.4,82,RELIEF_DEPTH,REAR_Z+1))
collar = rounded(*INSERT,3,FLANGE_DEPTH-.1,SLEEVE_DEPTH+.1)
collar = collar.cut(box(129.4,82,FLANGE_DEPTH-1,SLEEVE_DEPTH+2))
bezel = face.union(collar)
for x,y in HOLES:
    end = (1 if x>0 else -1)*63.0
    pad = box(abs(end-x)+8,10,MOUNT_Z,3,(end+x)/2,y)
    bore = cq.Workplane('XY',origin=(x,y,MOUNT_Z-1)).circle(2).extrude(5)
    bezel = bezel.union(pad.cut(bore))
bezel = bezel.clean()
assert abs(bezel.val().BoundingBox().zmax - REAR_Z) < .01
assert bezel.intersect(box(129.2,81.8,REAR_Z-1,.5)).val().Volume() < 1e-6
for x,y in HOLES:
    probe = cq.Workplane('XY',origin=(x,y,MOUNT_Z-.1)).circle(1.99).extrude(3.2)
    assert bezel.intersect(probe).val().Volume() < 1e-6
face_gauge = rounded(*FLANGE,6,0,2).cut(box(*APERTURE,-1,4))
insert_gauge = rounded(*INSERT,3,0,3).cut(rounded(129.4,86.4,1,-1,5))
report = {'units':'mm','status':'FIT PROTOTYPE - rear hardware clearance unverified',
          'holes_xy_front_view_y_up':HOLES,'mount_z':MOUNT_Z,
          'sleeve_depth_from_dash_mm':SLEEVE_DEPTH,'rear_z':REAR_Z,
          'assumed_glass_rear_relief':RELIEF_DEPTH,'parts':{}}
for name,part in [('bezel_PROTOTYPE',bezel),('face_fit_gauge',face_gauge),('dash_fit_gauge',insert_gauge)]:
    solid=part.val()
    assert solid.isValid(), name
    assert len(part.solids().vals())==1, name
    cq.exporters.export(part,str(OUT/(name+'.step')))
    cq.exporters.export(part,str(OUT/(name+'.stl')),tolerance=.05,angularTolerance=.1)
    restored=cq.importers.importStep(str(OUT/(name+'.step'))).val()
    assert restored.isValid()
    assert abs(restored.Volume()-solid.Volume())<.01
    bb=solid.BoundingBox()
    report['parts'][name]={'valid':True,'solids':1,'volume_mm3':solid.Volume(),
        'bounding_box_mm':[bb.xlen,bb.ylen,bb.zlen]}
# Regression check: the bezel volume must match the previous prototype build.
assert abs(bezel.val().Volume()-56998.419100247)<.1
(OUT/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
