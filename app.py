"""Read-only local screen coach. No game input, network, or screenshot storage."""
import sys, ctypes, threading, queue, time, tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from solver import ATTR,NAMES,EVENTS,STAGE,GROUP,recognize,recommend,infer_attributes
from ocr import WindowsOCR,read_game_frame,capture
from game_window import list_windows,capture_game,client_size
from roles import ROLES,role_from_text,initial_fallback
import learned
if sys.platform=='win32':
    try: ctypes.windll.user32.SetProcessDPIAware()
    except Exception: pass
class Coach:
    def __init__(self,root):
        self.root=root;root.title('小宁 · 生存大冒险指南 v1.14')
        height=min(850,max(440,root.winfo_screenheight()-90));root.geometry(f'500x{height}');root.minsize(470,min(610,height))
        self.timer=None;self.rect=None;self.hwnd=None;self.running=False;self.generation=0;self.busy=False;self.ocr=None
        self.qin=queue.Queue();self.qout=queue.Queue();self.learned=learned.load();self.last_ocr=None;self.last_confirmed=None;self.top_candidate=None
        self.stage=None;self.seen=[];self.last_event=None;self.last_q=None;self.stable=None;self.stable_count=0
        self.event=tk.StringVar();self.role=tk.StringVar();self.q=tk.IntVar(value=1);self.score=tk.StringVar(value='—');self.progress=tk.StringVar(value='题号：—  |  本轮积分：—');self.stats=[tk.StringVar() for _ in ATTR]
        self.status=tk.StringVar(value='打开盒子、官方微端或网页游戏答题页，再点定位')
        self.top=tk.BooleanVar(value=True);root.attributes('-topmost',True)
        self.frame=tk.StringVar(value='未识别');self.summary=tk.StringVar(value='等待题目…')
        self.build(); threading.Thread(target=self.worker,daemon=True).start()
        root.after(100,self.poll);root.protocol('WM_DELETE_WINDOW',self.close)
    def build(self):
        f=ttk.Frame(self.root,padding=14);f.pack(fill='both',expand=True)
        ttk.Label(f,text='生存大冒险 · 智能推荐',font=('Microsoft YaHei UI',18,'bold')).pack(anchor='w')
        ttk.Label(f,text='本地识别 · 不截图存盘 · 不自动点击',foreground='#447060').pack(anchor='w',pady=(0,8))
        b=ttk.Frame(f);b.pack(fill='x')
        ttk.Button(b,text='① 定位游戏窗口',command=self.bind_game).pack(side='left')
        ttk.Button(b,text='手动框选',command=self.select).pack(side='left',padx=(3,0))
        self.start=ttk.Button(b,text='② 开始识别',command=self.toggle);self.start.pack(side='left',padx=6)
        ttk.Checkbutton(b,text='置顶',variable=self.top,command=lambda:self.root.attributes('-topmost',self.top.get())).pack(side='right')
        ttk.Label(f,textvariable=self.status,wraplength=460,foreground='#78581d').pack(anchor='w',pady=8)
        info=ttk.LabelFrame(f,text='识别结果（不可靠时请手动核对）',padding=8);info.pack(fill='x')
        ttk.Label(info,text='选择角色').grid(row=0,column=0,columnspan=2,sticky='w')
        self.roles=ttk.Combobox(info,state='readonly',values=list(ROLES),textvariable=self.role,width=18)
        self.roles.grid(row=0,column=2,columnspan=4,sticky='ew');self.roles.bind('<<ComboboxSelected>>',self.select_role)
        info.grid_columnconfigure(2,weight=1)
        self.cb=ttk.Combobox(info,state='readonly',values=NAMES,textvariable=self.event,width=22)
        self.cb.grid(row=1,column=0,columnspan=3,sticky='ew');self.cb.bind('<<ComboboxSelected>>',self.event_selected)
        ttk.Label(info,text='题号').grid(row=1,column=3)
        ttk.Spinbox(info,from_=1,to=10,textvariable=self.q,width=4).grid(row=1,column=4)
        ttk.Button(info,text='新一轮',command=self.reset).grid(row=1,column=5)
        for j,a in enumerate(ATTR):
            r=2+j//3;c=2*(j%3)
            ttk.Label(info,text=a).grid(row=r,column=c,pady=5)
            ttk.Entry(info,textvariable=self.stats[j],width=5).grid(row=r,column=c+1,pady=5,sticky='w')
        ttk.Button(info,text='手动核对并推荐',command=self.manual).grid(row=4,column=0,columnspan=3,pady=(3,0),sticky='ew')
        ttk.Button(info,text='记住此题（仅文本）',command=self.remember).grid(row=4,column=3,columnspan=3,pady=(3,0),sticky='ew')
        self.quick=ttk.Button(info,text='确认首选候选',command=self.confirm_candidate,state='disabled');self.quick.grid(row=5,column=0,columnspan=6,sticky='ew',pady=(3,0))
        ttk.Label(f,textvariable=self.progress,font=('Microsoft YaHei UI',13,'bold'),foreground='#285849').pack(anchor='w',pady=(8,2))
        ttk.Label(f,textvariable=self.frame,wraplength=460).pack(anchor='w',pady=(3,2))
        ttk.Label(f,textvariable=self.summary,font=('Microsoft YaHei UI',14,'bold'),foreground='#205b45',wraplength=460).pack(anchor='w',pady=(8,4))
        result_frame=ttk.Frame(f);result_frame.pack(fill='both',expand=True)
        scrollbar=ttk.Scrollbar(result_frame,orient='vertical');scrollbar.pack(side='right',fill='y')
        self.result=tk.Text(result_frame,height=11,yscrollcommand=scrollbar.set,wrap='word',font=('Microsoft YaHei UI',10),relief='flat',background='#f2f4f0',padx=8,pady=8)
        self.result.pack(side='left',fill='both',expand=True);scrollbar.configure(command=self.result.yview);self.result.configure(state='disabled')
        ttk.Label(f,text='题库：2026-09 社区资料，非官方。估计分不是保证。',foreground='#666666',wraplength=460).pack(anchor='w',pady=(5,0))
    def clear(self,summary='等待识别…',body=''):
        self.summary.set(summary);self.result.configure(state='normal');self.result.delete('1.0','end');self.result.insert('end',body);self.result.configure(state='disabled')
    def reset(self):
        self.generation+=1;self.stage=None;self.seen=[];self.last_event=None;self.last_q=None;self.stable=None;self.stable_count=0
        self.last_confirmed=None;self.last_ocr=None;self.event.set('');self.role.set('');self.q.set(1);self.score.set('—');self.progress.set('题号：—  |  本轮积分：—')
        for s in self.stats:s.set('')
        self.clear();self.status.set('已开始新一轮；等待读取')
    def pause(self):
        self.running=False;self.generation+=1;self.stable=None;self.stable_count=0
        if self.timer is not None:
            self.root.after_cancel(self.timer);self.timer=None
        self.start.configure(text='② 开始识别')
    def select_role(self,_=None):
        self.pause()
        role=self.role.get()
        if role in ROLES:
            self.stage=None;self.seen=[];self.last_event=None;self.last_q=None;self.last_confirmed=None;self.q.set(1);self.score.set('0');self.progress.set('开局题号：1/10  |  开局积分：0')
            for v,n in zip(self.stats,ROLES[role]):v.set(str(n))
            self.clear('初始六维已填入')
            self.status.set('仅用于新一轮首题；中途请以实际六维为准，点开始识别继续。')
    def bind_game(self):
        self.pause()
        try:found=list_windows()
        except Exception as e:self.status.set(str(e));return False
        if not found:
            self.status.set('未找到游戏窗口，请打开官方微端/盒子/网页，或手动框选游戏内容。');return False
        if len(found)>1:
            dialog=tk.Toplevel(self.root);dialog.title('选择要读取的游戏窗口');dialog.transient(self.root)
            ttk.Label(dialog,text='仅捕获你选中的游戏窗口').pack(padx=10,pady=8)
            lb=tk.Listbox(dialog,width=55,height=min(8,len(found)));lb.pack(padx=10,pady=4)
            for hwnd,title in found:lb.insert('end',title)
            lb.selection_set(0);answer=[]
            def choose(_=None):
                sel=lb.curselection()
                if sel:answer.append(found[sel[0]][0]);dialog.destroy()
            ttk.Button(dialog,text='确定',command=choose).pack(pady=8)
            lb.bind('<Double-Button-1>',choose);dialog.grab_set();self.root.wait_window(dialog)
            if not answer:return False
            self.hwnd=answer[0]
        else:self.hwnd=found[0][0]
        self.rect=None
        try:w,h=client_size(self.hwnd)
        except Exception as e:self.status.set(str(e));return False
        self.status.set(f'已定位游戏窗口 {w}×{h}。浏览器内会尝试自动寻找游戏区域。')
        return True
    def select(self):
        self.pause();self.hwnd=None;self.root.withdraw()
        d=tk.Toplevel(self.root);d.attributes('-fullscreen',True);d.attributes('-topmost',True);d.attributes('-alpha',.30)
        c=tk.Canvas(d,bg='black',cursor='crosshair',highlightthickness=0);c.pack(fill='both',expand=True)
        c.create_text(20,18,text='拖动框选完整游戏画面（不含窗口标题栏）；Esc 取消',fill='white',anchor='nw',font=('Microsoft YaHei UI',16))
        data={}
        def press(e):
            data['xy']=(e.x_root,e.y_root);data['r']=c.create_rectangle(e.x,e.y,e.x,e.y,outline='#00ff88',width=3);data['local']=(e.x,e.y)
        def move(e):
            if 'r' in data:c.coords(data['r'],*data['local'],e.x,e.y)
        def done(e=None):
            if e and 'xy' in data:
                x,y=data['xy'];x2,y2=e.x_root,e.y_root
                rect=(min(x,x2),min(y,y2),max(x,x2),max(y,y2))
                if rect[2]-rect[0]>=450 and rect[3]-rect[1]>=280:
                    self.rect=rect;self.status.set(f'已框选 {rect[2]-rect[0]}×{rect[3]-rect[1]}。将工具移到游戏外侧，再开始识别。')
                else:self.status.set('框选太小，请重选完整游戏区域')
            d.destroy();self.root.deiconify();self.root.lift()
        c.bind('<ButtonPress-1>',press);c.bind('<B1-Motion>',move);c.bind('<ButtonRelease-1>',done);d.bind('<Escape>',lambda e:done());d.focus_force()
    def toggle(self):
        if self.running:self.pause();self.status.set('已暂停，不再获取新图像');return
        if not self.rect and self.hwnd is None and not self.bind_game():return
        self.running=True;self.generation+=1;self.start.configure(text='暂停识别')
        self.status.set('正在自动读屏，请保持游戏完整可见')
        self.timer=self.root.after(100,self.tick)
    def overlaps(self):
        self.root.update_idletasks()
        x,y=self.root.winfo_rootx(),self.root.winfo_rooty();w,h=self.root.winfo_width(),self.root.winfo_height()
        a,b,c,d=self.rect
        return max(a,x)<min(c,x+w) and max(b,y)<min(d,y+h) and self.root.state()=='normal'
    def tick(self):
        if not self.running:return
        if not self.busy:
            if self.hwnd is None and self.overlaps():
                self.status.set('工具窗口遮住了识别区域，请移到游戏外面')
                self.clear('等待无遮挡画面')
            else:
                self.busy=True;self.qin.put((self.generation,self.hwnd,self.rect))
        self.timer=self.root.after(1300,self.tick)
    def worker(self):
        while True:
            job=self.qin.get()
            if job is None:break
            gen,hwnd,rect=job
            try:
                if self.ocr is None:self.ocr=WindowsOCR()
                with (capture_game(hwnd) if hwnd is not None else capture(rect)) as im:
                    result=read_game_frame(self.ocr,im)
                self.qout.put((gen,result,None))
            except Exception as ex:self.qout.put((gen,None,str(ex)))
    def poll(self):
        try:
            while True:
                gen,data,error=self.qout.get_nowait();self.busy=False
                if gen!=self.generation or not self.running:continue
                if error:
                    self.pause();self.status.set('识别启动/运行失败：'+error);self.clear('可以使用手动推荐')
                else:self.accept(data)
        except queue.Empty:pass
        self.root.after(100,self.poll)
    def accept(self,data):
        question,lines,character,attrs,raw,score,progress_q=data
        self.last_ocr=(question,tuple(lines),progress_q)
        event,confidence,alternatives=recognize(question,lines,self.learned,STAGE.get(progress_q))
        self.frame.set('角色：'+str(character or '未读到')+' | 题干：'+''.join(question.split())+'\n选项：'+' / '.join(lines))
        detected=role_from_text(character)
        if detected:self.role.set(detected)
        if event is None:
            self.stable=None;self.stable_count=0
            self.event.set('')
            mismatch=None
            if progress_q is not None:
                unrestricted,_,other=recognize(question,lines,self.learned)
                if unrestricted is not None and EVENTS[NAMES[unrestricted]]['stage']!=STAGE.get(progress_q):
                    mismatch=NAMES[unrestricted]
                    alternatives=other
            self.top_candidate=alternatives[0][0] if not mismatch and alternatives and alternatives[0][1]>=.35 else None
            self.quick.configure(text='确认：'+self.top_candidate if self.top_candidate else '确认首选候选',state='normal' if self.top_candidate else 'disabled')
            if progress_q is not None and progress_q>1 and None in attrs:
                attrs=infer_attributes(self.last_confirmed,progress_q,score,attrs)
            for v,n in zip(self.stats,attrs):v.set('' if n is None else str(n))
            self.score.set('—' if score is None else str(score))
            if progress_q is not None:self.q.set(progress_q)
            self.progress.set(f'题号：{progress_q if progress_q is not None else "—"}/10  |  本轮积分：{self.score.get()}')
            # Preserve fresh numeric readings and rank likely questions at the top for manual confirmation.
            names=[name for name,_ in alternatives]
            self.cb.configure(values=names+[n for n in NAMES if n not in names])
            self.clear('未可靠匹配，暂不推荐','候选：'+str(alternatives))
            if mismatch:
                self.status.set('题目像「'+mismatch+'」，但与画面题号阶段不一致，暂不推荐。请核对题号和题目。')
            else:
                self.status.set('题目不确定，已保留本帧数值。若网页/微端有边框，请手动框选完整游戏画面。')
            return
        self.top_candidate=None;self.quick.configure(text='确认首选候选',state='disabled')
        self.event.set(NAMES[event])
        stage=EVENTS[NAMES[event]]['stage'];qs=[k for k,v in STAGE.items() if v==stage]
        if progress_q is not None and progress_q not in qs:
            self.stable=None;self.stable_count=0;self.clear('正在切换题目…')
            self.progress.set('等待题号与题目一致');return
        # The live marker takes precedence. An inferred number is explicitly labelled.
        if progress_q is not None:q=progress_q;source='画面'
        elif self.stage==stage and self.last_event==event and self.last_q in qs:q=self.last_q;source='估计'
        elif self.stage==stage:q=min(qs[-1],qs[0]+len(self.seen));source='估计'
        else:q=qs[0];source='估计'
        if stage==1 and q==1 and None in attrs:
            fallback=initial_fallback(self.role.get(),attrs)
            if fallback is not None:attrs=fallback
        inferred=False
        if progress_q is not None and None in attrs and q>1:
            updated=infer_attributes(self.last_confirmed,q,score,attrs)
            inferred=updated!=attrs
            attrs=updated
        for v,n in zip(self.stats,attrs):v.set('' if n is None else str(n))
        self.score.set('—' if score is None else str(score))
        self.progress.set(f'题号：{q}/10（{source}）  |  本轮积分：{self.score.get()}')
        if None in attrs or attrs[-1]==0:
            self.stable=None;self.stable_count=0;self.clear('属性读数不全，请核对','OCR原始属性：'+str(raw))
            self.status.set('未使用上一题的属性猜答案。可暂停后手动补齐。');return
        # Confirm all fields including score and progress before issuing advice.
        snapshot=(event,attrs,q,score)
        if snapshot==self.stable:self.stable_count+=1
        else:self.stable=snapshot;self.stable_count=1;self.clear('等待第二帧确认…')
        if self.stable_count<2:return
        if self.last_q is not None and q<self.last_q:self.stage=None;self.seen=[]
        if self.stage!=stage:self.stage=stage;self.seen=[]
        if event not in self.seen:self.seen.append(event)
        self.last_event=event;self.last_q=q;self.q.set(q)
        if progress_q==q and score is not None:self.last_confirmed=(q,event,tuple(attrs),score)
        stat_source='前题与积分校验补全' if inferred else ('首题初始属性补全' if any(x is None for x in data[3]) else '画面六维')
        self.status.set(f'已匹配（匹配分 {confidence:.0%}） · {stat_source} · 题号{source}')
        self.show(event,attrs,q,lines,score)
    def event_selected(self,_=None):
        if self.event.get() in NAMES:
            self.pause()
            stage=EVENTS[self.event.get()]['stage']
            if STAGE.get(self.q.get())!=stage:self.q.set(next(q for q,s in STAGE.items() if s==stage))
    def confirm_candidate(self):
        if not self.top_candidate:return
        self.pause()
        candidate=self.top_candidate
        if not messagebox.askyesno('核对题目','确认屏幕实际事件是「'+candidate+'」？'):
            return
        self.event.set(candidate)
        stage=EVENTS[candidate]['stage']
        if STAGE.get(self.q.get())!=stage:self.q.set(next(q for q,s in STAGE.items() if s==stage))
        self.manual()
    def remember(self):
        self.pause()
        if not self.last_ocr or self.event.get() not in NAMES:
            self.status.set('请先识别画面，再从下拉栏确认正确题目。');return
        question,lines,progress=self.last_ocr
        try:
            q=int(self.q.get());event=self.event.get()
            if progress is not None and progress!=q:
                raise ValueError('当前题号与读取的题号不符，请重新识别。')
            if not messagebox.askyesno('仅保存文字','确认这道题是「'+event+'」？\n只在本地保存题干与四个选项文字；不保存画面、属性、日志。'):
                return
            self.learned=learned.add(event,question,list(lines),q)
            self.manual()
            self.status.set('已记住这道题的文字；以后优先匹配。点击开始识别继续。')
        except Exception as e:self.status.set('未保存：'+str(e))
    def manual(self):
        self.pause()
        try:
            event=NAMES.index(self.event.get());attrs=tuple(int(v.get()) for v in self.stats);q=int(self.q.get())
            score=int(self.score.get()) if self.score.get().isdigit() else None
            self.show(event,attrs,q,score=score);self.status.set('手动核对模式；点击开始识别可恢复自动。')
        except Exception as e:self.clear('无法推荐',str(e))
    def show(self,event,attrs,q,lines=None,score=None):
        try:rows=recommend(event,tuple(attrs),int(q),tuple(self.seen) if self.stage==EVENTS[NAMES[event]]['stage'] else ())
        except Exception as e:self.clear('请核对题号和属性',str(e));return
        if lines:
            for row in rows:
                visible=''.join(lines[row['index']-1].split())
                if visible:row['text']=visible
        best=rows[0];note='（题库存疑）' if best['uncertain'] else ''
        self.summary.set(f"推荐第 {best['index']} 项：{best['text']} {note}")
        buf=[]
        for r in sorted(rows,key=lambda x:x['index']):
            changes='、'.join(a+f'{n:+}' for a,n in zip(ATTR,r['delta']) if n) or '无'
            flag=' ▲推荐' if r==best else (' · 有更优选项' if r.get('dominated') else '')
            if r.get('route_note'):flag+='（'+r['route_note']+'）'
            pred=f"预计本轮总分 {score+r['total']:.1f}" if score is not None else f"本关及后续估计 {r['total']:.1f}"
            buf.append(f"{r['index']}. {r['text']}{flag}\n  本关{r['score']}分 · {'成功' if r['success'] else '失败'} · 属性{changes}\n  {pred}分"+(' · 数据待核' if r['uncertain'] else ''))
        self.result.configure(state='normal');self.result.delete('1.0','end');self.result.insert('end','\n\n'.join(buf));self.result.configure(state='disabled')
    def close(self):
        self.pause();self.qin.put(None)
        if self.ocr:
            try:self.ocr.close()
            except Exception: pass
        self.root.destroy()
if __name__=='__main__':
    root=tk.Tk();app=Coach(root);root.mainloop()
