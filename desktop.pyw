"""Windows tray & local control panel. Run with pythonw.exe."""
import sys, os, queue, threading, subprocess, logging, ctypes
from pathlib import Path
from logging.handlers import RotatingFileHandler
from app_paths import DATA_DIR as ROOT
os.chdir(ROOT)
log=logging.getLogger('legacy'); log.setLevel(logging.INFO)
handler=RotatingFileHandler(ROOT/'desktop.log',maxBytes=512_000,backupCount=2,encoding='utf-8'); handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s')); log.addHandler(handler)
class LogStream:
    def write(self,s):
        if s.strip(): log.info(s.strip())
        return len(s)
    def flush(self): pass
sys.stdout=LogStream();sys.stderr=LogStream()

def fatal(message):
    log.error(message); ctypes.windll.user32.MessageBoxW(None,str(message),'Legacy Display',0x10)

def autostart(enabled=None):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
        name='LegacyDisplayV42'
        command=subprocess.list2cmdline([sys.executable,'--silent'] if getattr(sys,'frozen',False) else [str(Path(sys.executable).with_name('pythonw.exe')),str(ROOT/'desktop.pyw'),'--silent'])
        if enabled is True: winreg.SetValueEx(key,name,0,winreg.REG_SZ,command)
        elif enabled is False:
            try:winreg.DeleteValue(key,name)
            except FileNotFoundError:pass
        try:return winreg.QueryValueEx(key,name)[0]==command
        except FileNotFoundError:return False

def main():
    from server import dpi_setup
    dpi_setup()
    import tkinter as tk
    from tkinter import ttk, messagebox
    import pystray
    from PIL import Image,ImageDraw
    from desktop_service import DesktopService,load_settings,save_settings
    # Per-user mutex prevents duplicate tray apps. HTTP bind also protects older server.
    k=ctypes.windll.kernel32; k.CreateMutexW.restype=ctypes.c_void_p; k.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
    mutex=k.CreateMutexW(None,False,'Local\\LegacyDisplayV42Desktop'); duplicate=k.GetLastError()==183
    if not mutex:raise RuntimeError('Cannot create application lock.')
    if duplicate:
        k.CloseHandle(ctypes.c_void_p(mutex)); fatal('Legacy Display is already running. Open it from the system tray.');return
    svc=DesktopService(); settings=load_settings(); events=queue.Queue(); busy=False; quitting=False; last={'running':False,'roles':{},'urls':{}}
    root=tk.Tk(); root.title('Legacy Display 1.0'); root.geometry('650x640');root.minsize(600,600);root.configure(bg='#111827')
    style=ttk.Style(root);style.theme_use('clam');style.configure('.',background='#111827',foreground='#e5e7eb',font=('Segoe UI',10));style.configure('TFrame',background='#111827');style.configure('Card.TFrame',background='#1e293b');style.configure('Card.TLabel',background='#1e293b',foreground='#e5e7eb');style.configure('Title.TLabel',font=('Segoe UI',22,'bold'));style.configure('Sub.TLabel',foreground='#94a3b8');style.configure('TButton',background='#334155',foreground='#ffffff',padding=8);style.map('TButton',background=[('active','#475569'),('disabled','#1e293b')]);style.configure('TEntry',fieldbackground='#e2e8f0',foreground='#111827');style.configure('TCheckbutton',background='#111827',foreground='#e5e7eb');style.map('TCheckbutton',background=[('active','#111827')]);
    wrap=ttk.Frame(root,padding=22);wrap.pack(fill='both',expand=True)
    ttk.Label(wrap,text='Legacy Display',style='Title.TLabel').pack(anchor='w');ttk.Label(wrap,text='V1.0  /  Multi-device desktop edition',style='Sub.TLabel').pack(anchor='w',pady=(0,12))
    status=tk.StringVar(value='Starting…'); ttk.Label(wrap,textvariable=status,wraplength=550).pack(anchor='w',pady=(0,8))
    cards={}; ips=tk.StringVar(); combo=ttk.Combobox(wrap,textvariable=ips,state='readonly');combo.pack(fill='x',pady=(0,8))
    def copy(role):
        urls=last.get('urls',{}).get(role,[]); match=next((u for u in urls if u.split('/')[2]==ips.get()),None)
        if not match:messagebox.showinfo('Legacy Display','Start the server and connect to Wi-Fi first.');return
        root.clipboard_clear();root.clipboard_append(match);status.set(role+' private link copied. Keep it private.')
    for r,title,sub in [('ipad','iPad 2','1024 × 768  ·  Legacy Delta'),('iphone','iPhone 14 Plus','856 × 1852  ·  Portrait / Modern JPEG')]:
        row=ttk.Frame(wrap,style='Card.TFrame',padding=10);row.pack(fill='x',pady=4)
        left=ttk.Frame(row,style='Card.TFrame');left.pack(side='left',fill='x',expand=True)
        ttk.Label(left,text=title,style='Card.TLabel',font=('Segoe UI',12,'bold')).pack(anchor='w');ttk.Label(left,text=sub,style='Card.TLabel').pack(anchor='w')
        v=tk.StringVar(value='Waiting');cards[r]=v;ttk.Label(left,textvariable=v,style='Card.TLabel').pack(anchor='w')
        ttk.Button(row,text='Copy private link',command=lambda r=r:copy(r)).pack(side='right')
    opts=ttk.Frame(wrap);opts.pack(fill='x',pady=10);port=tk.StringVar(value=str(settings['port']));idle=tk.StringVar(value=str(settings['idle_seconds']));touch=tk.BooleanVar(value=settings['touch']);auto=tk.BooleanVar(value=autostart())
    ttk.Label(opts,text='Port').grid(row=0,column=0,sticky='w');ttk.Entry(opts,textvariable=port,width=9).grid(row=0,column=1,padx=(5,18));ttk.Label(opts,text='Idle timeout (s)').grid(row=0,column=2);ttk.Entry(opts,textvariable=idle,width=9).grid(row=0,column=3,padx=5)
    ttk.Checkbutton(opts,text='Allow shared mouse control (trusted Wi-Fi only)',variable=touch).grid(row=1,column=0,columnspan=4,sticky='w',pady=(7,0))
    def toggle_auto():
        try:autostart(auto.get())
        except OSError as e:auto.set(not auto.get());messagebox.showerror('Autostart',str(e))
    ttk.Checkbutton(opts,text='Start silently when I sign in to Windows',variable=auto,command=toggle_auto).grid(row=2,column=0,columnspan=4,sticky='w')
    bar=ttk.Frame(wrap);bar.pack(fill='x',pady=5)
    def work(action):
        nonlocal busy
        if busy:return
        busy=True;status.set('Applying…' if action=='apply' else 'Stopping…' if action in ('stop','exit') else 'Starting…')
        for b in buttons:b.configure(state='disabled')
        def worker():
            try:
                if action in ('apply','stop','exit'):svc.stop()
                if action in ('start','apply'):svc.start(settings.copy())
                events.put(('done',action))
            except BaseException as e:log.exception('Service operation failed');events.put(('error',(action,str(e))))
        threading.Thread(target=worker,daemon=True).start()
    def apply():
        nonlocal settings
        try:settings=save_settings(dict(port=int(port.get()),idle_seconds=int(idle.get()),touch=bool(touch.get())))
        except (ValueError,OSError) as e:messagebox.showerror('Settings',str(e));return
        work('apply')
    def hide():root.withdraw()
    def show():root.deiconify();root.lift();root.focus_force()
    def quit_app():
        nonlocal quitting
        quitting=True
        if not busy:work('exit')
    buttons=[ttk.Button(bar,text='Apply / restart',command=apply),ttk.Button(bar,text='Start',command=lambda:work('start')),ttk.Button(bar,text='Stop',command=lambda:work('stop'))]
    for b in buttons:b.pack(side='left',padx=(0,6))
    ttk.Button(bar,text='Hide to tray',command=hide).pack(side='right')
    ttk.Label(wrap,text='FPS, quality and render scale remain in each Safari viewer.\nClose hides this panel; use tray Exit to detach the virtual displays.',style='Sub.TLabel',wraplength=550).pack(anchor='w',pady=5)
    ttk.Button(wrap,text='Open diagnostic log',command=lambda:os.startfile(str(ROOT/'desktop.log'))).pack(anchor='w')
    root.protocol('WM_DELETE_WINDOW',hide)
    image=Image.new('RGBA',(64,64),(0,0,0,0));d=ImageDraw.Draw(image);d.rounded_rectangle((3,5,61,53),radius=8,fill='#2563eb');d.rectangle((10,12,54,44),fill='#111827');d.rectangle((27,53,37,59),fill='#2563eb');d.rectangle((20,59,44,62),fill='#2563eb')
    tray=pystray.Icon('LegacyDisplay',image,'Legacy Display 1.0',menu=pystray.Menu(pystray.MenuItem('Open control panel',lambda *_:events.put(('show',None)),default=True),pystray.MenuItem('Start server',lambda *_:events.put(('start',None))),pystray.MenuItem('Stop server',lambda *_:events.put(('stop',None))),pystray.MenuItem('Exit',lambda *_:events.put(('exit',None)))))
    def tray_worker():
        try:tray.run()
        except BaseException as e:log.exception('Tray failed');events.put(('tray_error',str(e)))
    threading.Thread(target=tray_worker,daemon=True).start()
    def tick():
        nonlocal busy,last,quitting
        while True:
            try:kind,payload=events.get_nowait()
            except queue.Empty:break
            if kind=='show':show()
            elif kind in ('start','stop'):work(kind)
            elif kind=='exit':quit_app()
            elif kind=='tray_error':show();messagebox.showwarning('Tray unavailable',payload);root.protocol('WM_DELETE_WINDOW',quit_app)
            elif kind in ('done','error'):
                busy=False
                for b in buttons:b.configure(state='normal')
                action=payload if kind=='done' else payload[0]
                if kind=='error':show();messagebox.showerror('Legacy Display',payload[1]);status.set('Error — see diagnostic log')
                if action=='exit':tray.stop();root.destroy();return
                if quitting:work('exit')
        snap=svc.snapshot()
        if snap is not None:
            changed=snap.get('running')!=last.get('running');last=snap
            if changed and not busy:status.set('Server running on local network' if snap['running'] else 'Server stopped')
            for r,v in cards.items():v.set(snap['roles'].get(r,'Stopped'))
            addresses=[u.split('/')[2] for u in snap['urls'].get('ipad',[])];combo['values']=addresses
            if ips.get() not in addresses:ips.set(addresses[0] if addresses else '')
        root.after(700,tick)
    if '--silent' in sys.argv:hide()
    work('start');root.after(100,tick)
    try:root.mainloop()
    finally:
        try:svc.stop()
        except Exception:log.exception('Cleanup failed')
        tray.stop();k.CloseHandle(ctypes.c_void_p(mutex))
if __name__=='__main__':
    try:main()
    except BaseException as exc:log.exception('Desktop launch failed');fatal(str(exc))
