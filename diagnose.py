"""Read-only display diagnostics. No topology changes or access tokens."""
import ctypes, struct
from server import dpi_setup
import auto_display as a
from multi_display import role_of, Controller

dpi_setup()
u=a.api()
print(a.describe(a.active_displays()))
paths,modes=a.raw_ccd(u)
for t in a.ccd_targets(u):
    r=role_of(t)
    if not r: continue
    p=next(p for p in paths if a.target_key(p)==t['key'])
    size=struct.unpack_from('<II',modes[p.source.mode],16) if p.source.mode!=a.INVALID and p.source.mode<len(modes) else None
    print(r,'active source size:',size,'rotation:',p.target.rotation)
for r,s in Controller().saved.items():
    try: print(r,'saved source size:',struct.unpack_from('<II',bytes.fromhex(s['source'])),'rotation:',s['rotation'],'desktop:',s['position'])
    except (KeyError,ValueError,TypeError,struct.error) as exc: print(r,'invalid saved profile:',exc)
