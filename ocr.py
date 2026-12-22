"""Local OCR and screen sampling. No files are created for images."""
import io, base64, json, os, subprocess, sys, re
from pathlib import Path
from PIL import Image,ImageGrab,ImageOps,ImageDraw,ImageFont
from solver import UI,ATTR
ROOT=Path(__file__).resolve().parent
class WindowsOCR:
    def __init__(self):
        ps=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        self.proc=subprocess.Popen([str(ps),'-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'ocr_worker.ps1')],
                                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                   text=True,encoding='utf-8',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            ready=json.loads(self.proc.stdout.readline())
            if not ready.get('ready'): raise RuntimeError(str(ready))
        except Exception:
            self.close();raise RuntimeError('Windows 中文 OCR 未成功启动。请检查简体中文 OCR 语言包。')
    def read(self,images,languages=None,boxes=False):
        blobs=[]
        for image in images:
            with io.BytesIO() as buf:
                image.save(buf,format='PNG')
                blobs.append(base64.b64encode(buf.getvalue()).decode('ascii'))
        self.proc.stdin.write(json.dumps({'images':blobs,'languages':languages or ['zh']*len(blobs),'boxes':boxes})+'\n');self.proc.stdin.flush()
        line=self.proc.stdout.readline()
        if not line:raise RuntimeError('OCR 进程已退出')
        data=json.loads(line)
        if 'error' in data:raise RuntimeError(data['error'])
        key='boxes' if boxes else 'texts'
        if len(data.get(key,[]))!=len(images):raise RuntimeError('OCR 返回不完整')
        return data[key]
    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        try:self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:self.proc.kill()
def crop(image,roi,factor=2):
    w,h=image.size
    x,y,rw,rh=roi
    box=(round(x*w/1147),round(y*h/720),round((x+rw)*w/1147),round((y+rh)*h/720))
    c=image.crop(box).convert('RGB')
    return c.resize((max(1,c.width*factor),max(1,c.height*factor)),Image.Resampling.LANCZOS)
def digit_mask(image,threshold):
    """Select the white digits and low-health red digits, excluding dull brown background."""
    rgb=image.convert('RGB')
    mask=Image.new('L',rgb.size)
    try:
        mask.putdata([255 if (round(.299*r+.587*g+.114*b)>=threshold or
                      (r>=max(125,threshold-65) and r-g>=55 and r-b>=45 and r>=1.55*max(g,1)))
                      else 0 for r,g,b in rgb.getdata()])
    finally:rgb.close()
    return mask
def digit_image(image,threshold):
    # The known game layout displays white numbers. Add a readable English
    # anchor because Windows OCR sometimes ignores single-character digits.
    gray=digit_mask(image,threshold)
    box=gray.getbbox()
    font=ImageFont.truetype(str(Path(os.environ['SystemRoot'])/'Fonts'/'arial.ttf'),32)
    out=Image.new('RGB',(200,60),'black')
    ImageDraw.Draw(out).text((5,10),'Value',fill='white',font=font)
    if box:
        ink=gray.crop(box)
        if ink.height>=4 and .08<=ink.width/max(1,ink.height)<=2.7:
            ink=ink.resize((max(1,round(ink.width*31/ink.height)),31),Image.Resampling.LANCZOS)
            out.paste(ink.convert('RGB'),(100,14))
    return out
def parse_num(s,relaxed=False,max_value=30):
    s=re.sub(r'\s','',s).lower()
    if relaxed and s.startswith('value'):
        s='value'+s[5:].translate(str.maketrans({'i':'1','l':'1','o':'0'}))
    m=re.fullmatch(r'value(\d{1,3})',s)
    if not m:return None
    n=int(m.group(1))
    return n if 0<=n<=max_value else None
def agree_numbers(a,b,max_value=30):
    x,y=parse_num(a,max_value=max_value),parse_num(b,max_value=max_value)
    if x is None and y is not None and parse_num(a,True,max_value)==y:x=y
    if y is None and x is not None and parse_num(b,True,max_value)==x:y=x
    # Both independent thresholded numeric crops may use I/l and O consistently.
    # This ROI contains only digits plus the fixed Value prefix. No other letter
    # substitutions are allowed, and conflicting values still block advice.
    if x is None and y is None:
        x,y=parse_num(a,True,max_value),parse_num(b,True,max_value)
    return x if x==y else None

# Ten markers measured from the 940x590 real game client, normalized to 1147x720.
PROGRESS_X=(374,438,508,578,648,718,788,858,928,996)
def progress_question(image):
    im=image.resize((1147,720),Image.Resampling.BILINEAR).convert('RGB')
    features=[]
    try:
        for x in PROGRESS_X:
            with im.crop((x-25,111,x+25,179)) as patch:
                pix=list(patch.getdata())
                bright=sum(max(v)>=160 and (min(v)>=85 or max(v)-min(v)>=70) for v in pix)
                white=sum(min(v)>=135 for v in pix)
                features.append((white,bright))
        # Current portrait has a much brighter neutral face/highlight than gold completed markers.
        white_rank=sorted(range(10),key=lambda i:features[i][0],reverse=True)
        i=white_rank[0];best=features[i][0];second=features[white_rank[1]][0]
        if best>=85 and best>=second*1.6+45 and all(v[1]<180 for v in features[i+1:]):
            return i+1
        # Alternative: completed markers are bright and contiguous, future slots dark.
        active=[i for i,(_,b) in enumerate(features) if b>=350]
        if active and active==list(range(active[-1]+1)) and all(features[j][1]<150 for j in range(active[-1]+1,10)):
            # Require the last bright marker to be distinctly portrait-like, not just completed gold.
            i=active[-1]
            if features[i][0]>=40 and (i==0 or features[i][1]>=max(v[1] for v in features[:i])*1.25):
                return i+1
        return None
    finally:im.close()
def fallback_numbers(ocr,digit_crops,raw,nums):
    # Re-read only missing digits at alternate thresholds. Correctly handle e.g. Value 4 / blank.
    indices=[i for i,n in enumerate(nums) if n is None]
    if not indices:return nums
    extra=[digit_image(digit_crops[i],t) for i in indices for t in (165,210,245)]
    try: texts=ocr.read(extra,['en']*len(extra))
    finally:
        for im in extra:im.close()
    nums=list(nums)
    for j,i in enumerate(indices):
        readings=list(raw[2*i:2*i+2])+list(texts[3*j:3*j+3])
        parsed=[parse_num(v,True) for v in readings]
        valid=[v for v in parsed if v is not None]
        # At least two independent readable variants, no conflicting number.
        if len(valid)>=2 and len(set(valid))==1:nums[i]=valid[0]
    return nums

def read_frame(ocr,image):
    l=UI['layout']
    text_crops=[crop(image,l['question_roi']),*[crop(image,r) for r in l['option_ocr_rois']],crop(image,l['character_roi'],3)]
    digit_crops=[crop(image,(l['attr_rows'][a][0]-5,l['attr_rows'][a][1]-2,l['attr_rows'][a][2]+11,l['attr_rows'][a][3]+4),2) for a in ATTR]
    score_crop=crop(image,(65,99,105,37),2)
    crops=text_crops+[digit_image(im,t) for im in digit_crops for t in (195,230)]+[digit_image(score_crop,t) for t in (155,190)]
    try:
        texts=ocr.read(crops,['zh']*6+['en']*14)
        raw=texts[6:18]
        nums=[agree_numbers(*raw[i:i+2]) for i in range(0,len(raw),2)]
        nums=fallback_numbers(ocr,digit_crops,raw,nums)
    finally:
        for im in crops+digit_crops+[score_crop]:im.close()
    score=agree_numbers(*texts[18:20],max_value=100)
    q=progress_question(image)
    if q==1 and score is None:score=0 # confirmed initial progress implies zero earned points
    return texts[0],texts[1:5],texts[5],tuple(nums),raw,score,q
def capture(rect):
    return ImageGrab.grab(bbox=rect,all_screens=True).convert('RGB')

def locate_from_lines(lines,size):
    """Estimate the game content rectangle using three fixed visible UI labels."""
    def clean(s):return re.sub(r'\s+','',s)
    def center(item):
        x,y,w,h=item['rect'];return x+w/2,y+h/2
    titles=[v for v in lines if '生存大冒险' in clean(v.get('text',''))]
    scores=[v for v in lines if '生存积分' in clean(v.get('text',''))]
    stats=[v for v in lines if '生存属性' in clean(v.get('text',''))]
    if not scores or not stats:return None
    W,H=size
    results=[]
    for sc in scores:
        sx,sy=center(sc)
        for st in stats:
            ax,ay=center(st)
            scale_y=(ay-sy)/141.
            if not .30<=scale_y<=3.0 or abs(ax-sx)>45*scale_y:continue
            for title in titles or [None]:
                scale_x=(center(title)[0]-sx)/(588.-120.) if title else scale_y
                if not .80*scale_y<=scale_x<=1.20*scale_y:continue
                x0=sx-120*scale_x;y0=sy-76*scale_y
                x1=x0+1147*scale_x;y1=y0+720*scale_y
                tolerance=max(12,25*scale_y)
                if x0 < -tolerance or y0 < -tolerance or x1>W+tolerance or y1>H+tolerance:continue
                rect=(max(0,round(x0)),max(0,round(y0)),min(W,round(x1)),min(H,round(y1)))
                if rect[2]-rect[0]<400 or rect[3]-rect[1]<250:continue
                rank=(1 if title else 0)-abs(scale_x/scale_y-1)
                results.append((rank,rect))
    if not results:return None
    return max(results,key=lambda v:v[0])[1]

def locate_viewport(ocr,image):
    scale=min(1.,1800/max(image.size))
    sample=image if scale==1 else image.resize((round(image.width*scale),round(image.height*scale)),Image.Resampling.LANCZOS)
    try: data=ocr.read([sample],['zh'],boxes=True)
    finally:
        if sample is not image:sample.close()
    if not data:return None
    lines=data[0].get('lines',[])
    rect=locate_from_lines(lines,(round(image.width*scale),round(image.height*scale)))
    return tuple(round(v/scale) for v in rect) if rect else None

def read_game_frame(ocr,image):
    """Use the native layout when appropriate; otherwise locate game inside browser/client chrome."""
    w,h=image.size
    if abs(w/h-1147/720)<.055:
        direct=read_frame(ocr,image)
        # Three or more attributes, visible title text, and options indicate usable client crop.
        if sum(x is not None for x in direct[3])>=3 and sum(bool(x.strip()) for x in direct[1])>=2:
            return direct
    try:rect=locate_viewport(ocr,image)
    except Exception:rect=None
    if rect:
        with image.crop(rect) as game:return read_frame(ocr,game)
    # No invented viewport: manual region selection remains available.
    return read_frame(ocr,image)
