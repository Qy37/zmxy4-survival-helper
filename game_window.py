"""Find and read only the recognized game window. No input APIs."""
import sys,ctypes
from ctypes import wintypes as w
from PIL import ImageGrab
if sys.platform=='win32':
    u=ctypes.windll.user32
    u.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
    for name in ('IsWindowVisible','IsIconic','IsWindow'):
        getattr(u,name).argtypes=[w.HWND]
    u.GetClientRect.argtypes=[w.HWND,ctypes.POINTER(w.RECT)]
    u.GetWindowRect.argtypes=[w.HWND,ctypes.POINTER(w.RECT)]
    u.ClientToScreen.argtypes=[w.HWND,ctypes.POINTER(w.POINT)]
def title(hwnd):
    b=ctypes.create_unicode_buffer(500)
    u.GetWindowTextW(hwnd,b,len(b))
    return b.value
def is_game(s):
    t=s.lower()
    if '生存大冒险指南' in t or '推荐工具' in t:return False
    return ('造梦盒子' in t or 'duskeye' in t or '造梦西游' in t or '洪荒大劫篇' in t or '4399微端' in t or '4399游戏微端' in t or 'zmxy4' in t)
def list_windows():
    if sys.platform!='win32':return []
    found=[]
    CB=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    @CB
    def each(h,l):
        if u.IsWindowVisible(h):
            s=title(h)
            if is_game(s):found.append((h,s))
        return True
    u.EnumWindows(each,0)
    return found
def client_size(hwnd):
    r=w.RECT()
    if not u.GetClientRect(hwnd,ctypes.byref(r)):raise RuntimeError('无法取得游戏窗口尺寸')
    return r.right-r.left,r.bottom-r.top
def capture_game(hwnd):
    if not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd) or not is_game(title(hwnd)):
        raise RuntimeError('目标游戏窗口已经关闭或改变，请重新自动定位。')
    if u.IsIconic(hwnd):raise RuntimeError('游戏已最小化，请还原窗口再开始。')
    cw,ch=client_size(hwnd)
    if cw<400 or ch<250:raise RuntimeError('游戏窗口尺寸过小。')
    try:im=ImageGrab.grab(window=hwnd)
    except TypeError:raise RuntimeError('需要 Pillow 11.2.1 或更新版本支持窗口截图。')
    if im.size==(cw,ch):return im
    # Pillow versions or window decorations may return outer bounds instead.
    outer=w.RECT();origin=w.POINT()
    u.GetWindowRect(hwnd,ctypes.byref(outer));u.ClientToScreen(hwnd,ctypes.byref(origin))
    ow,oh=outer.right-outer.left,outer.bottom-outer.top
    if im.size==(ow,oh):
        x,y=origin.x-outer.left,origin.y-outer.top
        if x>=0 and y>=0 and x+cw<=ow and y+ch<=oh:
            cropped=im.crop((x,y,x+cw,y+ch));im.close();return cropped
    im.close();raise RuntimeError('捕获尺寸与游戏窗口不一致，请重新定位。')
