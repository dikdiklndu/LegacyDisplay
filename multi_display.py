"""Two independent MTT targets, CCD only. Never select a physical display."""
import ctypes, json, re, struct, time
from pathlib import Path
import auto_display as a
from app_paths import DATA_DIR
ROLES={'ipad':(256,1024,768),'iphone':(257,856,1852)}
GEOM=('left','top','width','height')

def check_source_size(role, width, height, rotation):
    # GDI desktop bounds and CCD source payload can differ for rotated VDDs.
    # Preserve the actual working source payload and target rotation as a pair.
    _,w,h=ROLES[role]
    if (width,height)==(w,h): return
    if role=='iphone' and (width,height)==(h,w) and rotation in (2,4): return
    raise RuntimeError(f'{role}: saved CCD source {width}x{height}, rotation={rotation}; expected desktop {w}x{h}. Re-enable correct display and run CHECK_DISPLAYS.bat.')


def role_of(t):
    p=t['path'].upper(); adapter=t['adapter'].upper()
    if not (p.startswith('\\\\?\\DISPLAY#MTT1337#') and adapter.startswith('\\\\?\\ROOT#DISPLAY#') and t['friendly'].upper()=='VDD BY MTT'): return None
    m=re.search(r'&UID(\d+)#',p)
    return next((r for r,(uid,_,__) in ROLES.items() if m and int(m[1])==uid),None)

def geom(d): return {k:d[k] for k in GEOM}
def signature(d): return (d['targets'][0]['path'],d['primary'],*(d[k] for k in GEOM))

def placement(saved, displays):
    x,y,w,h=saved
    def valid(x,y):
        overlap=lambda d:x<d['left']+d['width'] and x+w>d['left'] and y<d['top']+d['height'] and y+h>d['top']
        adjacent=lambda d: ((x==d['left']+d['width'] or x+w==d['left']) and max(y,d['top'])<min(y+h,d['top']+d['height'])) or ((y==d['top']+d['height'] or y+h==d['top']) and max(x,d['left'])<min(x+w,d['left']+d['width']))
        return not any(overlap(d) for d in displays) and any(adjacent(d) for d in displays if not d['virtual'])
    if valid(x,y): return x,y
    # Find a free edge on a physical screen; prefer below, then sides.
    for d in sorted((d for d in displays if not d['virtual']),key=lambda d:not d['primary']):
        l,t,r,b=d['left'],d['top'],d['left']+d['width'],d['top']+d['height']
        for xx,yy in [(l,b),(r-w,b),(r,t),(l-w,t),(l,t-h),(r-w,t-h),(r,b-h),(l-w,b-h)]:
            if valid(xx,yy): return xx,yy
    raise RuntimeError('No free physical edge for virtual monitor; adjust layout in Windows.')

class Controller:
    def __init__(self,cache=None):
        self.u=a.api(); self.cache=Path(cache or DATA_DIR / 'display_profiles.json'); self.saved={}
        if self.cache.exists():
            try:
                self.saved=json.loads(self.cache.read_text());
                if not isinstance(self.saved,dict): self.saved={}
            except (ValueError,OSError): self.saved={}
    def state(self):
        ds=a.active_displays(); physical=[d for d in ds if d['kind'] in ('internal','external')]; vs={}
        if not physical or sum(d['primary'] for d in physical)!=1: raise RuntimeError('No safe primary physical display.')
        for d in ds:
            if len(d['targets'])!=1: raise RuntimeError('Clone/unknown monitor; no automatic changes.')
            if d['virtual']:
                role=role_of(d['targets'][0]);
                if not role or role in vs or d['primary']: raise RuntimeError('Unexpected virtual monitor; no changes.')
                vs[role]=d
            elif d not in physical: raise RuntimeError('Unknown display; no changes.')
        paths,modes=a.raw_ccd(self.u)
        if len(paths)!=len(ds) or {a.target_key(p) for p in paths}!={d['targets'][0]['key'] for d in ds}: raise RuntimeError('Display layout changed; retry.')
        return ds,vs,paths,modes
    def geometry(self):
        return {r:geom(d) for r,d in self.state()[1].items()}
    def save(self,r,d,paths,modes):
        p=next(p for p in paths if a.target_key(p)==d['targets'][0]['key'])
        if p.source.mode==a.INVALID or p.source.mode>=len(modes) or modes[p.source.mode].type!=1: raise RuntimeError('Missing VDD source mode; not detaching.')
        _,w,h=ROLES[r]
        if (d['width'],d['height'])!=(w,h): raise RuntimeError(f'{r}: set Windows resolution to {w}x{h} first (currently {d["width"]}x{d["height"]}).')
        # Store mode payload only. Never reuse stale adapter LUIDs after reboot.
        sm=modes[p.source.mode]; sw,sh=struct.unpack_from('<II',sm,16); check_source_size(r,sw,sh,p.target.rotation)
        tm=modes[p.target.mode] if p.target.mode!=a.INVALID and p.target.mode<len(modes) else None
        self.saved[r]={'path':bytes(p).hex(),'source_id':p.source.id,'source':bytes(sm.data).hex(),'target':bytes(tm.data).hex() if tm is not None and tm.type==2 else None,'position':[d['left'],d['top'],w,h],'source_size':[sw,sh],'rotation':p.target.rotation,'scaling':p.target.scaling,'refresh':[p.target.refresh.num,p.target.refresh.den],'scan':p.target.scan,'tech':p.target.tech}
        tmp=self.cache.with_suffix('.tmp'); tmp.write_text(json.dumps(self.saved,indent=2)); tmp.replace(self.cache)
    def prepare(self):
        ds,vs,paths,modes=self.state()
        candidates=a.ccd_targets(self.u,all_paths=True)
        for r in ROLES:
            if len({t['key'] for t in candidates if role_of(t)==r})!=1: raise RuntimeError(f'{r}: exactly one MTT UID target required. Enable both virtual monitors in driver.')
            if r in vs: self.save(r,vs[r],paths,modes)
            elif r not in self.saved: raise RuntimeError(f'{r}: enable both virtual displays in Windows once before first start.')
        # Detach both together to avoid intermediate geometry dependencies.
        if vs:
            keys={d['targets'][0]['key'] for d in vs.values()}; keep=[p for p in paths if a.target_key(p) not in keys]
            a.apply_ccd(self.u,keep,modes); self.verify({},[d for d in ds if not d['virtual']])
    def verify(self,wanted,kept):
        end=time.monotonic()+6
        while True:
            try:
                ds,vs,_,_=self.state()
                if set(vs)==set(wanted):
                    actual={signature(d) for d in ds}; expected={signature(d) for d in kept}
                    if not expected<=actual: raise RuntimeError('Windows moved another display; inspect Display settings.')
                    return vs
            except RuntimeError as exc:
                last=str(exc)
            else: last='Unexpected active target set'
            if time.monotonic()>=end: raise RuntimeError(last)
            time.sleep(.2)
    def off(self,r):
        ds,vs,paths,modes=self.state()
        if r not in vs: return
        d=vs[r]; self.save(r,d,paths,modes)
        key=d['targets'][0]['key']; keep=[p for p in paths if a.target_key(p)!=key]
        a.apply_ccd(self.u,keep,modes)
        self.verify(set(vs)-{r},[x for x in ds if x is not d])
    def on(self,r):
        ds,vs,paths,modes=self.state()
        if r in vs: return geom(vs[r])
        s=self.saved[r]; _,w,h=ROLES[r]
        if s['position'][2:]!=[w,h]: raise RuntimeError('Saved resolution wrong; enable correct mode manually.')
        keys={t['key'] for t in a.ccd_targets(self.u,all_paths=True) if role_of(t)==r}
        if len(keys)!=1: raise RuntimeError('Missing/ambiguous VDD target '+r)
        allpaths,_=a.raw_ccd(self.u,1); used={a.source_key(p) for p in paths}
        choices=[p for p in allpaths if a.target_key(p) in keys and p.target.available and a.source_key(p) not in used]
        if not choices: raise RuntimeError('No unused VDD source for '+r)
        # Prefer same source ID, then any free source on this virtual adapter.
        choices.sort(key=lambda p:p.source.id!=s['source_id'])
        candidate=choices[0]
        # Reuse the previously working active path's flags and timing, but bind
        # identifiers to today's unused source and live target (LUIDs can change).
        vp=a.PathInfo.from_buffer_copy(bytes.fromhex(s['path'])) if s.get('path') else a.PathInfo.from_buffer_copy(candidate)
        vp.source.adapter=candidate.source.adapter; vp.source.id=candidate.source.id
        vp.target.adapter=candidate.target.adapter; vp.target.id=candidate.target.id
        vp.target.available=candidate.target.available; vp.target.tech=candidate.target.tech
        vp.flags|=1
        vp.target.rotation=s['rotation']; vp.target.scaling=s['scaling']; vp.target.refresh=a.Rational(*s['refresh']); vp.target.scan=s['scan']
        x,y=placement(s['position'],ds)
        def mode(payload,kind,part):
            m=a.ModeInfo(); m.type=kind; m.id=part.id; m.adapter=part.adapter
            raw=bytes.fromhex(payload)
            if len(raw)!=48: raise RuntimeError('Invalid saved CCD payload.')
            ctypes.memmove(ctypes.addressof(m)+16,raw,48)
            return m
        sm=mode(s['source'],1,vp.source)
        sw,sh=struct.unpack_from('<II',sm,16)
        check_source_size(r,sw,sh,vp.target.rotation)
        if (sw,sh)!=(w,h):
            print(f'{r}: restoring rotated CCD source {sw}x{sh}, rotation={vp.target.rotation}, desktop {w}x{h}',flush=True)
        struct.pack_into('<ii',sm,28,x,y); vp.source.mode=len(modes); modes.append(sm)
        vp.target.mode=a.INVALID
        if s['target'] and vp.target.tech==s['tech']:
            tm=mode(s['target'],2,vp.target); vp.target.mode=len(modes); modes.append(tm)
        a.apply_ccd(self.u,paths+[vp],modes)
        new=self.verify(set(vs)|{r},ds)[r]
        if (new['width'],new['height'])!=(w,h): raise RuntimeError('Unexpected active resolution for '+r)
        return geom(new)
