"""Target only the MikeTheTech VDD; never switch global Windows topology."""
import ctypes
from ctypes import wintypes as W
import sys
import struct
import time

class DisplayDevice(ctypes.Structure):
    _fields_ = [('cb', W.DWORD), ('DeviceName', W.WCHAR * 32),
                ('DeviceString', W.WCHAR * 128), ('StateFlags', W.DWORD),
                ('DeviceID', W.WCHAR * 128), ('DeviceKey', W.WCHAR * 128)]

class MonitorInfo(ctypes.Structure):
    _fields_ = [('cbSize', W.DWORD), ('rcMonitor', W.RECT), ('rcWork', W.RECT),
                ('dwFlags', W.DWORD), ('szDevice', W.WCHAR * 32)]


# Windows CCD API: classify the actual target rather than just the GDI adapter.
U32 = ctypes.c_uint32
I32 = ctypes.c_int32
class Luid(ctypes.Structure):
    _fields_ = [('low', U32), ('high', I32)]
class Rational(ctypes.Structure):
    _fields_ = [('num', U32), ('den', U32)]
class Source(ctypes.Structure):
    _fields_ = [('adapter', Luid), ('id', U32), ('mode', U32), ('flags', U32)]
class Target(ctypes.Structure):
    _fields_ = [('adapter', Luid), ('id', U32), ('mode', U32), ('tech', U32),
                ('rotation', U32), ('scaling', U32), ('refresh', Rational),
                ('scan', U32), ('available', I32), ('flags', U32)]
class PathInfo(ctypes.Structure):
    _fields_ = [('source', Source), ('target', Target), ('flags', U32)]
class ModeInfo(ctypes.Structure):
    # DISPLAYCONFIG_MODE_INFO: 16-byte header + 48-byte largest union.
    _fields_ = [('type', U32), ('id', U32), ('adapter', Luid), ('data', ctypes.c_uint64 * 6)]
class Header(ctypes.Structure):
    _fields_ = [('type', U32), ('size', U32), ('adapter', Luid), ('id', U32)]
class SourceName(ctypes.Structure):
    _fields_ = [('header', Header), ('name', W.WCHAR * 32)]
class TargetName(ctypes.Structure):
    _fields_ = [('header', Header), ('flags', U32), ('tech', U32),
                ('manufacturer', ctypes.c_uint16), ('product', ctypes.c_uint16),
                ('connector', U32), ('friendly', W.WCHAR * 64), ('path', W.WCHAR * 128)]
class AdapterName(ctypes.Structure):
    _fields_ = [('header', Header), ('path', W.WCHAR * 128)]

def ccd_targets(u, all_paths=False):
    flags = 1 if all_paths else 2  # QDC_ALL_PATHS / QDC_ONLY_ACTIVE_PATHS
    size = u.GetDisplayConfigBufferSizes
    size.argtypes = [U32, ctypes.POINTER(U32), ctypes.POINTER(U32)]; size.restype = I32
    query = u.QueryDisplayConfig
    query.argtypes = [U32, ctypes.POINTER(U32), ctypes.POINTER(PathInfo), ctypes.POINTER(U32), ctypes.POINTER(ModeInfo), ctypes.c_void_p]; query.restype = I32
    get = u.DisplayConfigGetDeviceInfo
    get.argtypes = [ctypes.POINTER(Header)]; get.restype = I32
    def info(cls, kind, adapter, idx):
        obj = cls(); obj.header = Header(kind, ctypes.sizeof(obj), adapter, idx)
        if get(ctypes.byref(obj.header)) != 0: return None
        return obj
    for _ in range(5):
        np, nm = U32(), U32()
        rc = size(flags, ctypes.byref(np), ctypes.byref(nm))
        if rc: raise RuntimeError('GetDisplayConfigBufferSizes error %d' % rc)
        paths, modes = (PathInfo * np.value)(), (ModeInfo * nm.value)()
        rc = query(flags, ctypes.byref(np), paths, ctypes.byref(nm), modes, None)
        if rc == 122: continue
        if rc: raise RuntimeError('QueryDisplayConfig error %d' % rc)
        result = []
        for p in paths[:np.value]:
            t = p.target
            if all_paths and not t.available: continue
            src = info(SourceName, 1, p.source.adapter, p.source.id)
            target = info(TargetName, 2, t.adapter, t.id)
            adapter = info(AdapterName, 4, t.adapter, 0)
            result.append(dict(source=src.name.upper() if src else '', tech=t.tech,
                friendly=target.friendly if target else '', path=target.path if target else '',
                adapter=adapter.path if adapter else '', active=bool(p.flags & 1),
                key=(t.adapter.low, t.adapter.high, t.id)))
        return result
    raise RuntimeError('Display layout changed during enumeration; retry.')

INTERNAL = {6, 11, 13, 0x80000000}

def is_mtt(label):
    # Exact hardware identity, not a generic HDMI/indirect display type.
    return 'root\\mttvdd' in label.lower() or 'root#mttvdd' in label.lower()

def classify(label, targets):
    if len(targets) != 1: return 'unknown'
    t = targets[0]
    # Actual user log reports HDMI (5) for VDD. Trust its root hardware ID.
    if is_mtt(label + ' ' + t['adapter']): return 'virtual'
    if t['tech'] in INTERNAL: return 'internal'
    return 'external' if t['tech'] not in (16,17,0xffffffff) else 'unknown'

def layout_is_safe(displays):
    physical = [d for d in displays if d['kind'] in ('internal','external')]
    virtual = [d for d in displays if d['kind'] == 'virtual']
    return (bool(physical) and sum(bool(d['primary']) for d in physical) == 1
        and len(virtual) <= 1 and not any(d['primary'] for d in virtual)
        and len(displays) == len(physical) + len(virtual))

def describe(displays):
    return '\n'.join('%s | %s | %s | primary=%s | %sx%s | %s' %
        (d['name'], d['label'], d['kind'], d['primary'], d['width'], d['height'],
         [(t['tech'], t['friendly'], t['adapter']) for t in d['targets']]) for d in displays)

def active_displays():
    if sys.platform != 'win32':
        raise RuntimeError('Auto display requires Windows.')
    u = ctypes.WinDLL('user32', use_last_error=True)
    enum_dev = u.EnumDisplayDevicesW
    enum_dev.argtypes = [W.LPCWSTR, W.DWORD, ctypes.POINTER(DisplayDevice), W.DWORD]
    enum_dev.restype = W.BOOL
    names = {}
    targets = ccd_targets(u)
    i = 0
    while True:
        dev = DisplayDevice(); dev.cb = ctypes.sizeof(dev)
        if not enum_dev(None, i, ctypes.byref(dev), 0): break
        names[dev.DeviceName.upper()] = dev.DeviceString + ' ' + dev.DeviceID
        i += 1
    result = []
    proc_type = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)
    u.GetMonitorInfoW.argtypes = [W.HMONITOR, ctypes.POINTER(MonitorInfo)]
    u.GetMonitorInfoW.restype = W.BOOL
    @proc_type
    def callback(hmon, hdc, rect, param):
        info = MonitorInfo(); info.cbSize = ctypes.sizeof(info)
        if u.GetMonitorInfoW(hmon, ctypes.byref(info)):
            name = info.szDevice.upper(); label = names.get(name, '')
            r = info.rcMonitor
            matching = [t for t in targets if t['source'] == name]
            kind = classify(label, matching)
            result.append(dict(name=name, label=label, kind=kind, targets=matching,
                virtual=kind == 'virtual',
                primary=bool(info.dwFlags & 1), left=r.left, top=r.top,
                width=r.right-r.left, height=r.bottom-r.top))
        return True
    u.EnumDisplayMonitors.argtypes = [W.HDC, ctypes.POINTER(W.RECT), proc_type, W.LPARAM]
    u.EnumDisplayMonitors.restype = W.BOOL
    if not u.EnumDisplayMonitors(None, None, callback, 0) or not result:
        raise RuntimeError('Cannot enumerate Windows displays.')
    return result

def layout():
    displays = active_displays()
    virtual = [d for d in displays if d['virtual'] and not d['primary']]
    safe = layout_is_safe(displays)
    return displays, virtual, safe

# DEVMODEW public layout (220 bytes on Windows, x86/x64).
# Read a driver-supported mode with EnumDisplaySettingsW before attaching.
DM_POSITION=0x20
DM_BITSPERPEL=0x40000
DM_PELSWIDTH=0x80000
DM_PELSHEIGHT=0x100000
DM_DISPLAYFLAGS=0x200000
DM_DISPLAYFREQUENCY=0x400000
CDS_UPDATEREGISTRY=1
CDS_TEST=2
DM_SIZE=220
_saved_mode=None
_saved_ccd=None
INVALID=0xffffffff

class ModeRejected(RuntimeError): pass

def api():
    if sys.platform != 'win32': raise RuntimeError('Windows required')
    u=ctypes.WinDLL('user32',use_last_error=True)
    u.EnumDisplayDevicesW.argtypes=[W.LPCWSTR,W.DWORD,ctypes.POINTER(DisplayDevice),W.DWORD]
    u.EnumDisplayDevicesW.restype=W.BOOL
    u.EnumDisplaySettingsW.argtypes=[W.LPCWSTR,U32,ctypes.c_void_p]
    u.EnumDisplaySettingsW.restype=W.BOOL
    u.ChangeDisplaySettingsExW.argtypes=[W.LPCWSTR,ctypes.c_void_p,ctypes.c_void_p,U32,ctypes.c_void_p]
    u.ChangeDisplaySettingsExW.restype=I32
    return u

def vdd_device(u):
    matches=[]; i=0
    while True:
        d=DisplayDevice(); d.cb=ctypes.sizeof(d)
        if not u.EnumDisplayDevicesW(None,i,ctypes.byref(d),0): break
        if is_mtt(d.DeviceID): matches.append((d.DeviceName.upper(),d.StateFlags))
        i+=1
    if len(matches)!=1:
        raise RuntimeError('Expected exactly one Root\\MttVDD display device, found '+repr(matches)+'. Driver must be enabled; no global switching attempted.')
    return matches[0]

def new_mode(raw=None):
    m=ctypes.create_string_buffer(raw,DM_SIZE) if raw is not None else ctypes.create_string_buffer(DM_SIZE)
    struct.pack_into('<HH',m,68,DM_SIZE,0)
    return m

def enum_mode(u,name,index):
    m=new_mode()
    if u.EnumDisplaySettingsW(name,index & 0xffffffff,m): return m
    return None

def dimensions(m): return struct.unpack_from('<II',m,172)
def position(m): return struct.unpack_from('<ii',m,76)

def physical_signature(displays):
    return sorted((d['label'],d['primary'],d['left'],d['top'],d['width'],d['height']) for d in displays if not d['virtual'])

def checked_layout():
    displays,virtual,safe=layout()
    if not safe: raise RuntimeError('Unsafe or unknown display layout; no changes made:\n'+describe(displays))
    return displays,virtual

def apply_mode(u,name,mode,flags=CDS_UPDATEREGISTRY):
    # Only this named VDD device; never NULL/global DisplaySwitch/SetDisplayConfig.
    rc=u.ChangeDisplaySettingsExW(name,mode,None,flags,None)
    if rc!=0: raise ModeRejected('VDD ChangeDisplaySettingsExW returned %d (device %s)'%(rc,name))

def wait_layout(want_virtual,before):
    deadline=time.monotonic()+8
    while True:
        displays,virtual,safe=layout()
        if safe and bool(virtual)==want_virtual:
            if physical_signature(displays)!=before:
                raise RuntimeError('Windows changed the physical layout; check Settings > Display:\n'+describe(displays))
            return virtual
        if time.monotonic()>=deadline:
            raise RuntimeError('VDD state did not change:\n'+describe(displays))
        time.sleep(.25)

def place_mode(mode,displays):
    # Attach on right of rightmost physical screen, with a shared edge.
    # Restore previous position if it is still adjacent and does not overlap.
    x,y=position(mode); w,h=dimensions(mode)
    def overlaps(d):
        return x<d['left']+d['width'] and x+w>d['left'] and y<d['top']+d['height'] and y+h>d['top']
    def adjacent(d):
        l,t,r,b=d['left'],d['top'],d['left']+d['width'],d['top']+d['height']
        return ((x==r or x+w==l) and max(y,t)<min(y+h,b)) or ((y==b or y+h==t) and max(x,l)<min(x+w,r))
    if any(overlaps(d) for d in displays) or not any(adjacent(d) for d in displays):
        right=max(displays,key=lambda d:d['left']+d['width'])
        x,y=right['left']+right['width'],right['top']
    struct.pack_into('<ii',mode,76,x,y)
    fields=struct.unpack_from('<I',mode,72)[0]
    struct.pack_into('<I',mode,72,fields|DM_POSITION|DM_PELSWIDTH|DM_PELSHEIGHT)
    return mode

def select_mode(u,name):
    if _saved_mode:
        m=new_mode(_saved_mode)
        if all(dimensions(m)): return m
    # After a reboot the registry may contain zero width/height from detaching.
    # Prefer the previous registry mode if valid; otherwise enumerate 1024x768.
    m=enum_mode(u,name,-2)
    if m is not None and all(dimensions(m)): return m
    first=None; preferred=None
    for i in range(1024):
        m=enum_mode(u,name,i)
        if m is None: break
        if not all(dimensions(m)): continue
        if first is None: first=m
        if dimensions(m)==(1024,768):
            preferred=m
            if struct.unpack_from('<I',m,184)[0]==60: break
    if preferred is not None: return preferred
    if first is not None: return first
    raise RuntimeError('No usable mode for VDD. Enable it manually in Windows Display settings once, then restart Legacy Display.')

def raw_ccd(u, flags=2):
    size=u.GetDisplayConfigBufferSizes
    size.argtypes=[U32,ctypes.POINTER(U32),ctypes.POINTER(U32)]; size.restype=I32
    query=u.QueryDisplayConfig
    query.argtypes=[U32,ctypes.POINTER(U32),ctypes.POINTER(PathInfo),ctypes.POINTER(U32),ctypes.POINTER(ModeInfo),ctypes.c_void_p]; query.restype=I32
    for _ in range(5):
        n,m=U32(),U32(); rc=size(flags,ctypes.byref(n),ctypes.byref(m))
        if rc: raise RuntimeError('CCD size error %d'%rc)
        paths,modes=(PathInfo*n.value)(),(ModeInfo*m.value)()
        rc=query(flags,ctypes.byref(n),paths,ctypes.byref(m),modes,None)
        if rc==122: continue
        if rc: raise RuntimeError('CCD query error %d'%rc)
        return [PathInfo.from_buffer_copy(p) for p in paths[:n.value]], [ModeInfo.from_buffer_copy(x) for x in modes[:m.value]]
    raise RuntimeError('CCD topology changed during enumeration')

def target_key(p): return (p.target.adapter.low,p.target.adapter.high,p.target.id)
def source_key(p): return (p.source.adapter.low,p.source.adapter.high,p.source.id)

def compact_ccd(paths,modes):
    result=[]; used=[]; mapping={}
    for raw in paths:
        p=PathInfo.from_buffer_copy(raw)
        # QDC without VIRTUAL_MODE_AWARE uses ordinary mode indices.
        for part in (p.source,p.target):
            i=part.mode
            if i==INVALID: continue
            if i>=len(modes): raise RuntimeError('Invalid CCD mode index; no change')
            if i not in mapping:
                mapping[i]=len(used); used.append(ModeInfo.from_buffer_copy(modes[i]))
            part.mode=mapping[i]
        result.append(p)
    return result,used

def apply_ccd(u,paths,modes):
    if not paths: raise RuntimeError('Refusing to remove all displays')
    paths,modes=compact_ccd(paths,modes)
    pp=(PathInfo*len(paths))(*paths); mm=(ModeInfo*len(modes))(*modes)
    call=u.SetDisplayConfig
    call.argtypes=[U32,ctypes.POINTER(PathInfo),U32,ctypes.POINTER(ModeInfo),U32]; call.restype=I32
    # Validate the exact configuration first. No ALLOW_CHANGES or global topology preset.
    rc=call(len(pp),pp,len(mm),mm,0x20|0x40)
    if rc: raise RuntimeError('SetDisplayConfig validation error %d; no changes applied'%rc)
    rc=call(len(pp),pp,len(mm),mm,0x20|0x80|0x200)
    if rc: raise RuntimeError('SetDisplayConfig apply error %d'%rc)

def ccd_snapshot(u,displays,virtual):
    paths,modes=raw_ccd(u)
    expected={d['targets'][0]['key'] for d in displays}
    if len(paths)!=len(displays) or {target_key(p) for p in paths}!=expected:
        raise RuntimeError('CCD layout changed; no change')
    key=virtual[0]['targets'][0]['key']
    v=[p for p in paths if target_key(p)==key]
    keep=[p for p in paths if target_key(p)!=key]
    if len(v)!=1 or not keep: raise RuntimeError('Unexpected VDD path count')
    return paths,modes,v[0],keep

def ccd_attach(u,displays,mode):
    if _saved_ccd is None: raise RuntimeError('No saved VDD path; extend VDD in Windows Display settings once and retry')
    oldp,oldm=_saved_ccd
    paths,modes=raw_ccd(u)
    expected={d['targets'][0]['key'] for d in displays}
    if len(paths)!=len(displays) or {target_key(p) for p in paths}!=expected:
        raise RuntimeError('Physical layout changed; no change')
    available,_=raw_ccd(u,1)
    if not any(target_key(p)==target_key(oldp) and source_key(p)==source_key(oldp) and p.target.available for p in available):
        raise RuntimeError('Saved VDD path no longer available; enable VDD manually')
    if any(source_key(p)==source_key(oldp) for p in paths): raise RuntimeError('VDD source conflicts with active display')
    vp=PathInfo.from_buffer_copy(oldp)
    for part in (vp.source,vp.target):
        i=part.mode
        if i==INVALID: continue
        if i>=len(oldm): raise RuntimeError('Invalid saved VDD mode')
        item=ModeInfo.from_buffer_copy(oldm[i])
        if item.type==1: # source mode: position at union offset 12
            x,y=position(mode)
            struct.pack_into('<ii',item,16+12,x,y)
        part.mode=len(modes); modes.append(item)
    apply_ccd(u,paths+[vp],modes)

def activate():
    displays,virtual=checked_layout(); u=api(); name,flags=vdd_device(u)
    if virtual:
        if virtual[0]['name']!=name: raise RuntimeError('VDD identity mismatch')
    else:
        if flags & 4: raise RuntimeError('VDD unexpectedly marked primary; no changes made')
        before=physical_signature(displays)
        mode=place_mode(select_mode(u,name),displays)
        try:
            apply_mode(u,name,mode,CDS_TEST)
            apply_mode(u,name,mode)
        except ModeRejected as e:
            print('GDI attach rejected; trying saved CCD path:',e,flush=True)
            current,v=checked_layout()
            if v or physical_signature(current)!=before: raise RuntimeError('Layout changed after GDI error; refusing fallback')
            ccd_attach(u,current,mode)
        virtual=wait_layout(True,before)
    return {k:virtual[0][k] for k in ('left','top','width','height')}

def deactivate():
    global _saved_mode, _saved_ccd
    displays,virtual=checked_layout()
    if not virtual: return
    u=api(); name,flags=vdd_device(u)
    if virtual[0]['name']!=name or flags&4: raise RuntimeError('VDD identity mismatch or primary display; no changes made')
    before=physical_signature(displays)
    old=enum_mode(u,name,-1)
    if old is None or not all(dimensions(old)): raise RuntimeError('Cannot save current VDD mode; not detaching')
    _saved_mode=old.raw
    # Save the exact CCD path for recovery if the driver rejects GDI attach.
    _saved_ccd=None
    try:
        paths,modes,vp,keep=ccd_snapshot(u,displays,virtual)
        _saved_ccd=(vp,modes)
    except Exception as e:
        print('CCD snapshot unavailable:',e,flush=True)
    m=new_mode(old.raw)
    # Do not request zero bpp or zero refresh rate. Only position/dimensions.
    struct.pack_into('<I',m,72,DM_POSITION|DM_PELSWIDTH|DM_PELSHEIGHT)
    struct.pack_into('<II',m,172,0,0)
    try:
        apply_mode(u,name,m)
    except ModeRejected as e:
        print('GDI detach rejected; trying CCD:',e,flush=True)
        current,v=checked_layout()
        if len(v)!=1 or v[0]['name']!=name or physical_signature(current)!=before:
            raise RuntimeError('Layout changed after GDI error; refusing fallback')
        paths,modes,vp,keep=ccd_snapshot(u,current,v)
        _saved_ccd=(vp,modes)
        apply_ccd(u,keep,modes)
    wait_layout(False,before)

if __name__=='__main__':
    if '--off' in sys.argv: deactivate(); print('Virtual display OFF')
    elif '--on' in sys.argv: print('Virtual display ON:',activate())
    else:
        displays,virtual,safe=layout()
        print(describe(displays)); print('Safe auto layout:',safe)
        print('VDD device:',vdd_device(api()))
        print('No display settings changed.')
