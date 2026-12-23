import unittest
from solver import *
from ocr import parse_num,agree_numbers,progress_question,PROGRESS_X,digit_mask,locate_from_lines,text_rois,text_ink_image,recover_text,read_frame
from PIL import Image,ImageDraw
from roles import ROLES,role_from_text,initial_fallback
from game_window import is_game
from question_hints import HINTS
import tempfile
from pathlib import Path
import learned
class SolverTest(unittest.TestCase):
    def test_all_events(self):
        self.assertEqual(len(NAMES),41)
        self.assertEqual(sum(len(e['options']) for e in EVENTS.values()),164)
        for i,k in enumerate(NAMES):
            self.assertEqual(recognize(k,[x['text'] for x in EVENTS[k]['options']])[0],i,k)
    def test_no_event_name_all_41_and_missing_option(self):
        # Title deliberately has no event name or keyword; options alone must identify.
        for i,k in enumerate(NAMES):
            ls=[x['text'] for x in EVENTS[k]['options']]
            stage=EVENTS[k]['stage']
            self.assertEqual(recognize('你走了一段路接下来你会',ls,stage_hint=stage)[0],i,k)
            for missing in range(4):
                clipped=ls.copy();clipped[missing]=''
                self.assertEqual(recognize('你走了一段路接下来你会',clipped,stage_hint=stage)[0],i,(k,missing))
    def test_putuo_four_head_context_and_stage(self):
        # User reported the actual title lacks 四头虫; these are synthetic OCR/paraphrase replays,
        # not assertions about the verbatim game question.
        q='你来到了普陀山脚你会'
        idx=NAMES.index('四头虫')
        for ls in [
            ['帮四头虫','帮黑影','调解','逃开'],
            ['帮其中一方','站在黑影一边','出面调停','赶紧溜之大吉'],
            ['','站在黑影一边','劝和','逃离现场'],
            ['出手帮四头','站在那个人一边','劝和','迅速离开'],
        ]:
            self.assertEqual(recognize(q,ls,stage_hint=3)[0],idx,ls)
        self.assertIsNone(recognize(q,['关闭','帮助黑影','劝和','退出'],stage_hint=3)[0])
        self.assertIsNone(recognize(q,['帮助四头虫','帮助黑影','关闭','退出'],stage_hint=3)[0])
        self.assertIsNone(recognize(q,['帮黑影','帮四头虫','调解','逃开'],stage_hint=3)[0])
        self.assertIsNone(recognize(q,['帮四头虫','帮黑影','调解','逃开'],stage_hint=5)[0])
        water=['乘船去湖中心一探究竟','潜入湖底决战水之祖巫','大喊大叫把怪物引出来','找东海龙宫的伙伴来帮忙']
        self.assertEqual(recognize(q+'湖中央的漩涡底下正是法华灵洞',water)[0],NAMES.index('水之祖巫'))
        self.assertIsNone(recognize(q,water,stage_hint=3)[0])
    def test_wide_text_regions_and_retry(self):
        rois=text_rois(UI['layout'])
        self.assertEqual(len(rois),5)
        for r in rois:
            self.assertGreaterEqual(r[0]+r[2],1050)
        with Image.new('RGB',(3,1),(20,40,20)) as im:
            im.putpixel((1,0),(255,165,0));im.putpixel((2,0),(238,238,238))
            with text_ink_image(im,True) as q, text_ink_image(im,False) as o:
                self.assertEqual(q.getpixel((1,0)),(0,0,0))
                self.assertEqual(q.getpixel((2,0)),(255,255,255))
                self.assertEqual(o.getpixel((2,0)),(0,0,0))
                self.assertEqual(o.getpixel((0,0)),(255,255,255))
        class Reader:
            def __init__(self,alt):self.alt=alt;self.calls=0
            def read(self,images,languages):
                self.calls+=1
                self.assertions=(len(images),languages)
                return self.alt
        with Image.new('RGB',(1147,720)) as im:
            q='普陀山脚';ls=['','','','']
            alt=[q,'帮四头虫','帮黑影','调解','逃开'];reader=Reader(alt)
            self.assertEqual(recover_text(reader,im,q,ls,4,(3,4,3,5,3,3)),(q,alt[1:]))
            self.assertEqual(reader.calls,1)
            self.assertEqual(reader.assertions,(5,['zh']*5))
            self.assertEqual(recover_text(reader,im,q,alt[1:],4,(3,4,3,5,3,3)),(q,alt[1:]))
            self.assertEqual(reader.calls,1)
            wrong=Reader(['错误','关闭','确定','取消','返回'])
            self.assertEqual(recover_text(wrong,im,q,ls,4,(3,4,3,5,3,3)),(q,ls))
    def test_adaptive_character_and_threshold_routes(self):
        event=NAMES.index('危险任务')
        monkey=ROLES['小猴（悟空）']; rabbit=ROLES['小玉（玉兔）']
        self.assertEqual(recommend(event,monkey,1)[0]['index'],1)
        self.assertEqual(recommend(event,rabbit,1)[0]['index'],4)
        # Same total stats, very different terminal question coverage.
        attack=(10,4,4,4,4,4); luck=(4,4,4,4,10,4)
        self.assertEqual(sum(attack),sum(luck))
        self.assertGreater(estimate(attack,10),estimate(luck,10))
        # Raising battle beyond every final threshold adds no expected final score.
        self.assertEqual(estimate(attack,10),estimate((11,4,4,4,4,4),10))
        self.assertEqual(estimate((10,4,4,4,4,0),10),0.)
    def test_opening_close_score_route(self):
        e=NAMES.index('商品买卖必备')
        rows=recommend(e,ROLES['小玉（玉兔）'],1)
        best=rows[0];second=next(r for r in rows if r['index']==2)
        self.assertEqual(best['index'],4)
        self.assertTrue(best['route_note'])
        self.assertGreater(second['value'],best['value'])
        self.assertLessEqual(second['value']-best['value'],1.)
        for initial in ROLES.values():
            for event in GROUP[1]:
                rows=recommend(event,initial,1);best=rows[0]
                top=max((r for r in rows if not r['dominated']),key=lambda r:r['value'])
                self.assertFalse(best['dominated'])
                if best.get('route_note'):
                    self.assertEqual(best['score'],top['score'])
                    self.assertEqual(best['after'][-1],top['after'][-1])
                    self.assertLessEqual(top['value']-best['value'],1.)
    def test_short_camp_options_retry(self):
        q='在联盟集会所前遇到观音菩萨，她邀请你加入联盟阵营。你决定加入'
        initial=['','虎阵营','','']
        labels=['加入青龙阵营','加入白虎阵营','加入朱雀阵营','加入玄武阵营']
        event=NAMES.index('观音邀请加阵营')
        self.assertIsNone(recognize(q,initial,stage_hint=3)[0])
        class Reader:
            def __init__(self,short):self.short=short;self.calls=[]
            def read(self,images,languages):
                self.calls.append(len(images));return ['',*initial] if len(images)==5 else self.short
        with Image.new('RGB',(940,590),(10,31,22)) as im:
            good=Reader(labels)
            title,read=recover_text(good,im,q,initial,6,(8,4,4,6,3,3))
            self.assertEqual(recognize(title,read,stage_hint=3)[0],event)
            self.assertEqual(good.calls,[5,4])
            # Wrong order or no corroborating option evidence must still be rejected.
            self.assertEqual(recover_text(Reader(labels[::-1]),im,q,initial,6,(8,4,4,6,3,3)),(q,initial))
            self.assertEqual(recover_text(Reader(['','','','']),im,q,initial,6,(8,4,4,6,3,3)),(q,initial))
        self.assertEqual(recommend(event,(8,4,4,6,3,3),6)[0]['index'],2)
    def test_unknown(self):
        for lines in [['','','',''],['设置','关闭','确认','退出'],['攻击','攻击','攻击','攻击']]:
            self.assertIsNone(recognize('',lines)[0])
    def test_q7_and_learning(self):
        q='观音正在阻止通天教主释放十二祖巫你加入任何一方都将直接影响结局你会'
        ls=['与观音合作阻止十二祖巫被释放维护世界和平','与通天教主合作释放十二祖巫制造洪荒大劫好浑水摸鱼','谁给的好处多就跟谁合作','只是路过打个酱油']
        e,_,_=recognize(q,ls);self.assertEqual(NAMES[e],'观音vs通天')
        self.assertEqual(recommend(e,(6,8,7,3,4,3),7)[0]['index'],3)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.json';rows=learned.add('观音vs通天',q,ls,7,p)
            self.assertEqual(learned.load(p),rows)
            self.assertEqual(recognize(q,ls,rows)[0],e)
            with self.assertRaises(ValueError):learned.add('观音vs通天',q,ls,4,p)
    def test_santa_and_inference(self):
        q='今夜失眠来到屋顶数星星正巧遇到圣诞老公公正在钻烟囱你会'
        ls=['偷偷靠近偷走圣诞老公公的坐骑','看圣诞老公公不爽上云一顿暴打','含情脉脉上云跟圣诞老公公要礼包','什么也不做悄悄离云']
        e,_,_=recognize(q,ls)
        self.assertEqual(NAMES[e],'圣诞老人')
        self.assertEqual(recommend(e,(4,4,3,5,3,3),2)[0]['index'],1)
        first=NAMES.index('商品买卖必备')
        # A verified starting state and the exact points/current partial fields imply one next state.
        state=(3,4,3,6,3,3)
        points,after,_,_=outcome(state,first,3)
        partial=(None,after[1],after[2],after[3],after[4],after[5])
        self.assertEqual(infer_attributes((1,first,state,0),2,points,partial),after)
        self.assertEqual(infer_attributes((1,first,state,0),3,points,partial),partial)
    def test_gold_final_real(self):
        e,_,_=recognize('你所在的未央宫即将崩塌前方金光灿灿的怪物正是金之祖巫接下来你会',['勇闯未央宫决战金之祖巫','土豪爷爷我要跟你做朋友','将金之祖巫引到玄武门','溜之大吉'])
        self.assertEqual(NAMES[e],'金之祖巫')
        rows=recommend(e,(9,10,6,3,4,3),10);self.assertTrue(all(r['score']==9 for r in rows))
    def test_all_curated_long_forms(self):
        self.assertEqual(set(HINTS),set(NAMES))
        for k,v in HINTS.items():
            q='冒险途中你遇到了'+v[0][0]+'你会怎么做'
            ls=['现在选择'+a[0]+'然后继续冒险' for a in v[1:]]
            e,c,candidates=recognize(q,ls,stage_hint=EVENTS[k]['stage'])
            self.assertEqual(NAMES[e] if e is not None else None,k,(k,c,candidates))
    def test_stage_and_order_guard(self):
        self.assertIsNone(recognize('你遇见金之祖巫',['勇闯决战','交个朋友','引到玄武门','溜之大吉'],stage_hint=2)[0])
        self.assertIsNone(recognize('你遇见金之祖巫',['溜之大吉','引到玄武门','交个朋友','勇闯决战'],stage_hint=5)[0])
    def test_real_game_text_replay(self):
        cases=[('危险任务', 1, '在你准备离开村子去冒险时族长想交给你一个很危险的任务', ['坚定不移的接受任务', '我拒绝接受任务自己出去冒险', '默默不做声', '推荐你的仇敌']), ('圣诞老人', 2, '今夜失眠来到屋顶数星星正巧遇到圣诞老公公正在钻烟囱你会', ['偷偷靠近偷走圣诞老公公的坐骑', '看圣诞老公公不爽上去一顿暴打', '含情脉脉上去跟圣诞老公公要礼包', '什么也不做悄悄离去']), ('远洋大船', 2, '你来到须弥山角看到一艘远洋大船你会', ['和航海家学习航行经验再驾船出海', '直接上船出海寻宝', '邀上三五好友一起出游', '在船底凿个洞']), ('平安村', 3, '来到平安村只见有一小童被关在铁笼中有一鱼精看守', ['拿起武器决战斑衣鳜婆解救小童', '趁斑衣鳜婆捶觉时偷偷救出小童', '和斑衣鳜婆褡讪让她放了小童', '不管他离开平安村']), ('十八罗汉', 3, '听闻须弥山中有一座罗汉堂内有十趴座罗汉你会', ['挑战托罗汉', '在罗汉堂中打坐', '在罗雕像前跪拜', '拜欢鹊罗汉为师']), ('观音vs通天', 4, '观音正在阻止通天教主释放十二祖巫你加入任何一方都将直接影响结局你会', ['与观音合作阻止十二祖巫被释放维护世界和平', '与通天教主合作释放十二祖巫制造洪荒大劫好浑水摸鱼', '谁给的好处多就跟谁合作', '只是路过打个酱油']), ('唐僧受伤', 4, '在阻止通天教主释放十二祖巫过程中师徒几人走散了唐僧受了伤寻求你的帮助你会', ['送唐僧去看大夫', '替唐僧去寻找他的徒弟', '把唐僧的行踪情报卖给通天教主', '把唐僧赶走']), ('金之祖巫', 5, '你所在的未央宫即将崩塌前方金光灿灿的怪物正是金之祖巫', ['勇闯未央宫决战金之祖巫', '土豪爷爷我要跟你做朋友', '将金之祖巫引到玄武门', '溜之大吉'])]
        for name,stage,q,ls in cases:
            e,_,_=recognize(q,ls,stage_hint=stage)
            self.assertEqual(NAMES[e] if e is not None else None,name)
    def test_expanded_labels(self):
        # Expanded wording, separated words, and ordered alignment.
        self.assertGreater(sim('拿起武器决战然后解救小童','战斗救小童'),.5)
        self.assertIsNone(recognize('平安村',['关闭','确认','取消','退出'])[0])
        self.assertIsNone(recognize('遥远的山林',['关闭','确认','取消','退出'])[0])
    def test_dominance_and_temple(self):
        e=NAMES.index('深夜破庙')
        state=(3,4,5,3,6,5)
        a=outcome(state,e,0);b=outcome(state,e,2)
        self.assertEqual(a[0],9);self.assertEqual(b[0],9)
        self.assertTrue(dominates(b,a));self.assertFalse(dominates(a,b))
        rows=recommend(e,state,4)
        self.assertEqual(rows[0]['index'],3)
        self.assertTrue(next(r for r in rows if r['index']==1)['dominated'])
    def test_threshold(self):
        e=NAMES.index('通天教主')
        self.assertEqual(outcome((10,1,1,1,1,5),e,0)[0],19)
        self.assertEqual(outcome((9,1,1,1,1,5),e,0)[0],9)
        self.assertEqual(recommend(e,(10,1,1,1,1,5),10)[0]['index'],1)
    def test_dead(self):
        self.assertEqual(future((10,10,10,10,10,0),5,(),1),0.)
    def test_stage(self):
        with self.assertRaises(ValueError):recommend(0,(5,3,3,3,4,5),2)
    def test_real_game_example(self):
        e,_,_=recognize('族长想交给你一个很危险的任务',['坚定不移的接受任务','我拒绝接受任务自己出去冒险','默默不做声','推荐你的仇敌'])
        self.assertEqual(NAMES[e],'危险任务')
        self.assertEqual(recommend(e,ROLES['小玉（玉兔）'],1)[0]['index'],4)
        e,_,_=recognize('你来到须弥山角看到一艘远洋大船你会',['和航海家学习航行经验再驾船出海','直接上船出海寻宝','邀上三五好友一起出游','在船底凿个洞'])
        self.assertEqual(NAMES[e],'远洋大船')
        e,_,_=recognize('来到平安村，只见有一小童被关在铁笼中，有一鱼精看守',['拿起武器决战斑衣鳜婆解救小童','趁斑衣鳜婆捶觉时偷偷救出小童','和斑衣鳜婆褡讪让她放了小童','不管他离开平安村'])
        self.assertEqual(NAMES[e],'平安村')
        self.assertEqual(recommend(e,(5,6,7,3,4,3),4)[0]['index'],3)
    def test_roles(self):
        self.assertEqual(len(ROLES),7);self.assertEqual(role_from_text('小 玉'),'小玉（玉兔）')
        self.assertEqual(initial_fallback('小玉（玉兔）',(3,4,5,6,3,None)),(3,4,5,6,3,3))
        self.assertIsNone(initial_fallback('小玉（玉兔）',(3,5,5,6,3,None)))
    def test_red_health_and_browser_viewport(self):
        with Image.new('RGB',(30,30),(64,45,26)) as im:
            d=ImageDraw.Draw(im);d.rectangle((13,3,15,23),fill=(255,5,5));d.point((3,3),fill=(240,240,240))
            with digit_mask(im,230) as m:
                self.assertEqual(m.getpixel((14,12)),255);self.assertEqual(m.getpixel((3,3)),255);self.assertEqual(m.getpixel((1,1)),0)
        # Simulate game content embedded in a larger browser client with fixed UI anchors.
        x,y,scale=180,125,.82
        rows=[]
        for txt,cx,cy in [('生存大冒险',588,56),('本轮生存积分',120,76),('生存属性',120,217)]:
            rows.append({'text':txt,'rect':(x+cx*scale-35,y+cy*scale-10,70,20)})
        rect=locate_from_lines(rows,(1400,900));self.assertIsNotNone(rect)
        self.assertTrue(abs(rect[0]-x)<3 and abs(rect[1]-y)<3)
        self.assertTrue(abs(rect[2]-(x+1147*scale))<3 and abs(rect[3]-(y+720*scale))<3)
    def test_game_title(self):
        self.assertTrue(is_game('造梦盒子v1.9 - By Duskeye'));self.assertFalse(is_game('浏览器'))
        self.assertTrue(is_game('造梦西游4 - Microsoft Edge'));self.assertTrue(is_game('造梦西游online洪荒大劫篇'));self.assertFalse(is_game('造梦西游4推荐工具'))
    def test_score_and_progress(self):
        self.assertEqual(agree_numbers("Value 12","Value 12",100),12)
        self.assertEqual(agree_numbers("Value IO","Value 10",100),10)
        self.assertEqual(agree_numbers("Value IO","Value IO"),10)
        self.assertEqual(agree_numbers("Value lO","Value 1O"),10)
        self.assertIsNone(agree_numbers("Value IO","Value I1"))
        self.assertIsNone(agree_numbers("Value SO","Value SO"))
        self.assertIsNone(agree_numbers("Value 13","Value 12",100))
        self.assertEqual(agree_numbers("Value 100","Value 100",100),100)
        for q in (1,3,10):
            with Image.new("RGB",(1147,720),"black") as im:
                d=ImageDraw.Draw(im)
                for x in PROGRESS_X[:q-1]:d.ellipse((x-18,135,x+18,171),fill=(208,162,52))
                x=PROGRESS_X[q-1];d.ellipse((x-20,114,x+20,166),fill=(228,212,204))
                self.assertEqual(progress_question(im),q)
        with Image.new("RGB",(1147,720),"black") as im:self.assertIsNone(progress_question(im))
    def test_stats(self):
        with self.assertRaises(ValueError):recommend(0,(5,3,3,3,4,0),1)
        self.assertIsNone(parse_num('Value70'));self.assertEqual(parse_num('Value 10'),10)
        self.assertIsNone(parse_num('8'));self.assertIsNone(parse_num('Value 5 6'))
if __name__=='__main__':unittest.main()
