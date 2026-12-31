"""多人成语接龙：内置四字成语词库、同音/同字校验、计分、回合淘汰与状态序列化。

纯逻辑模块，不依赖 Qt 和网络，方便单元测试；界面和局域网协议分别放在
idiom_chain_dialog.py 和 lan_*.py。
"""
from __future__ import annotations

import json
import random
import re
import uuid
from dataclasses import dataclass
from typing import Iterable

IDIOM_LENGTH = 4
DEFAULT_HEARTS = 3
DEFAULT_TURN_SECONDS = 30
TURN_SECOND_OPTIONS = (20, 30, 45)
MIN_PLAYERS = 2
MAX_PLAYERS = 6
HINTS_PER_GAME = 2
HINT_OPTION_COUNT = 3
MODE_HOMOPHONE = "homophone"
MODE_EXACT = "exact"
MODES = (MODE_HOMOPHONE, MODE_EXACT)
DEFAULT_MODE = MODE_HOMOPHONE
MAX_SYNC_USED = 300
MAX_SYNC_CHAIN = 24

_ROOM_PATTERN = re.compile(r"^[0-9a-f]{6,32}$")
_PINYIN_PATTERN = re.compile(r"^[a-z]+$")
_ANSWER_STRIP = re.compile(r"[\s\u3000，。！？、；：\"'“”‘’《》〈〉（）()\[\]{}.,!?;:]+")

# 每行一条：成语 首字拼音 尾字拼音（无声调，同音即拼音字符串相同）。
# 只记录首尾两字读音：首字用于和上一成语末字匹配，尾字用于给下一位提示。
_RAW_BANK = """
一心一意 yi yi
一鸣惊人 yi ren
一帆风顺 yi shun
一往无前 yi qian
一马当先 yi xian
一举两得 yi de
一目了然 yi ran
一箭双雕 yi diao
一如既往 yi wang
一清二楚 yi chu
一知半解 yi jie
一诺千金 yi jin
一飞冲天 yi tian
一落千丈 yi zhang
一见钟情 yi qing
一网打尽 yi jin
一技之长 yi chang
一板一眼 yi yan
一成不变 yi bian
一鼓作气 yi qi
一五一十 yi shi
一视同仁 yi ren
一言为定 yi ding
一意孤行 yi xing
一蹴而就 yi jiu
一劳永逸 yi yi
一触即发 yi fa
一刀两断 yi duan
一尘不染 yi ran
一厢情愿 yi yuan
心想事成 xin cheng
心花怒放 xin fang
心旷神怡 xin yi
心照不宣 xin xuan
心直口快 xin kuai
心平气和 xin he
心满意足 xin zu
心惊胆战 xin zhan
心猿意马 xin ma
心口如一 xin yi
心心相印 xin yin
心领神会 xin hui
心不在焉 xin yan
心灰意冷 xin leng
心狠手辣 xin la
心驰神往 xin wang
心乱如麻 xin ma
心安理得 xin de
心明眼亮 xin liang
大器晚成 da cheng
大公无私 da si
大惊小怪 da guai
大材小用 da yong
大摇大摆 da bai
大名鼎鼎 da ding
大快人心 da xin
大显身手 da shou
大义灭亲 da qin
大智若愚 da yu
大彻大悟 da wu
大起大落 da luo
大有作为 da wei
大功告成 da cheng
大同小异 da yi
大相径庭 da ting
大张旗鼓 da gu
大展宏图 da tu
大鹏展翅 da chi
大喜过望 da wang
大发雷霆 da ting
大失所望 da wang
大获全胜 da sheng
大开眼界 da jie
大饱眼福 da fu
大步流星 da xing
大海捞针 da zhen
大千世界 da jie
大难不死 da si
大权在握 da wo
大刀阔斧 da fu
大吉大利 da li
天长地久 tian jiu
天经地义 tian yi
天翻地覆 tian fu
天南地北 tian bei
天罗地网 tian wang
天涯海角 tian jiao
天衣无缝 tian feng
天马行空 tian kong
天伦之乐 tian le
天公作美 tian mei
天朗气清 tian qing
天高云淡 tian dan
天寒地冻 tian dong
天昏地暗 tian an
天荒地老 tian lao
天造地设 tian she
天灾人祸 tian huo
天真烂漫 tian man
天赋异禀 tian bing
天随人愿 tian yuan
天壤之别 tian bie
天方夜谭 tian tan
天花乱坠 tian zhui
天差地别 tian bie
天作之合 tian he
天下太平 tian ping
天下无双 tian shuang
天各一方 tian fang
天女散花 tian hua
人山人海 ren hai
人杰地灵 ren ling
人定胜天 ren tian
人尽皆知 ren zhi
人仰马翻 ren fan
人声鼎沸 ren fei
人见人爱 ren ai
人寿年丰 ren feng
人才济济 ren ji
人浮于事 ren shi
人微言轻 ren qing
人满为患 ren huan
人心所向 ren xiang
人云亦云 ren yun
人面兽心 ren xin
人老珠黄 ren huang
人财两空 ren kong
人情冷暖 ren nuan
人强马壮 ren zhuang
人困马乏 ren fa
人各有志 ren zhi
人无完人 ren ren
人之常情 ren qing
人迹罕至 ren zhi
人烟稀少 ren shao
山清水秀 shan xiu
山穷水尽 shan jin
山明水秀 shan xiu
山高水长 shan chang
山珍海味 shan wei
山盟海誓 shan shi
山摇地动 shan dong
山崩地裂 shan lie
山重水复 shan fu
山高路远 shan yuan
山南海北 shan bei
山光水色 shan se
水落石出 shui chu
水到渠成 shui cheng
水滴石穿 shui chuan
水泄不通 shui tong
水深火热 shui re
水乳交融 shui rong
水天一色 shui se
水木清华 shui hua
水涨船高 shui gao
水清无鱼 shui yu
风和日丽 feng li
风调雨顺 feng shun
风花雪月 feng yue
风驰电掣 feng che
风起云涌 feng yong
风平浪静 feng jing
风雨同舟 feng zhou
风餐露宿 feng su
风吹草动 feng dong
风华正茂 feng mao
风卷残云 feng yun
风口浪尖 feng jian
风靡一时 feng shi
风声鹤唳 feng li
风霜雨雪 feng xue
风土人情 feng qing
风雨交加 feng jia
风雨无阻 feng zu
风云变幻 feng huan
风云际会 feng hui
风姿绰约 feng yue
风风火火 feng huo
风轻云淡 feng dan
风清气正 feng zheng
风生水起 feng qi
花好月圆 hua yuan
花红柳绿 hua lv
花团锦簇 hua cu
花枝招展 hua zhan
花言巧语 hua yu
花容月貌 hua mao
花天酒地 hua di
花前月下 hua xia
花开花落 hua luo
花香鸟语 hua yu
花繁叶茂 hua mao
日新月异 ri yi
日积月累 ri lei
日复一日 ri ri
日理万机 ri ji
日上三竿 ri gan
日薄西山 ri shan
日暮途穷 ri qiong
日久天长 ri chang
日进斗金 ri jin
日以继夜 ri ye
日月如梭 ri suo
日臻完善 ri shan
日落西山 ri shan
日晒雨淋 ri lin
春暖花开 chun kai
春华秋实 chun shi
春光明媚 chun mei
春风得意 chun yi
春风化雨 chun yu
春色满园 chun yuan
春意盎然 chun ran
春回大地 chun di
春寒料峭 chun qiao
春秋鼎盛 chun sheng
春兰秋菊 chun ju
春去秋来 chun lai
春风满面 chun mian
春花秋月 chun yue
春和景明 chun ming
秋高气爽 qiu shuang
秋毫无犯 qiu fan
秋月春风 qiu feng
秋收冬藏 qiu cang
秋风落叶 qiu ye
金玉满堂 jin tang
金碧辉煌 jin huang
金榜题名 jin ming
金戈铁马 jin ma
金枝玉叶 jin ye
金口玉言 jin yan
金科玉律 jin lv
金玉良言 jin yan
金鸡独立 jin li
金光闪闪 jin shan
金盆洗手 jin shou
金石为开 jin kai
金屋藏娇 jin jiao
金风送爽 jin shuang
火树银花 huo hua
火烧眉毛 huo mao
火冒三丈 huo zhang
火上浇油 huo you
火眼金睛 huo jing
火中取栗 huo li
火光冲天 huo tian
火急火燎 huo liao
土生土长 tu zhang
土崩瓦解 tu jie
土洋结合 tu he
雨过天晴 yu qing
雨后春笋 yu sun
雪中送炭 xue tan
雪上加霜 xue shuang
雪泥鸿爪 xue zhao
冰天雪地 bing di
冰清玉洁 bing jie
冰消瓦解 bing jie
冰雪聪明 bing ming
冰肌玉骨 bing gu
冰释前嫌 bing xian
云淡风轻 yun qing
云开见日 yun ri
云蒸霞蔚 yun wei
云消雾散 yun san
云泥之别 yun bie
云游四海 yun hai
云雾缭绕 yun rao
云山雾罩 yun zhao
星罗棋布 xing bu
星火燎原 xing yuan
星光灿烂 xing lan
星月交辉 xing hui
星移斗转 xing zhuan
星夜兼程 xing cheng
光明磊落 guang luo
光明正大 guang da
光怪陆离 guang li
光阴似箭 guang jian
光彩夺目 guang mu
光芒万丈 guang zhang
光宗耀祖 guang zu
光鲜亮丽 guang li
明辨是非 ming fei
明察秋毫 ming hao
明日黄花 ming hua
明枪暗箭 ming jian
明争暗斗 ming dou
明哲保身 ming shen
明心见性 ming xing
明目张胆 ming dan
明知故问 ming wen
明珠暗投 ming tou
暗无天日 an ri
暗度陈仓 an cang
暗送秋波 an bo
暗箭伤人 an ren
阳春白雪 yang xue
阳关大道 yang dao
阳光明媚 yang mei
阳奉阴违 yang wei
阴差阳错 yin cuo
阴晴圆缺 yin que
阴魂不散 yin san
阴谋诡计 yin ji
晴空万里 qing li
晴天霹雳 qing li
海阔天空 hai kong
海市蜃楼 hai lou
海枯石烂 hai lan
海纳百川 hai chuan
海底捞月 hai yue
海誓山盟 hai meng
海角天涯 hai ya
海晏河清 hai qing
海外奇谈 hai tan
海北天南 hai nan
江山如画 jiang hua
江郎才尽 jiang jin
江河日下 jiang xia
江山社稷 jiang ji
江天一色 jiang se
河清海晏 he yan
河东狮吼 he hou
湖光山色 hu se
湖光潋滟 hu yan
草长莺飞 cao fei
草木皆兵 cao bing
草船借箭 cao jian
草率从事 cao shi
草菅人命 cao ming
林林总总 lin zong
树大招风 shu feng
树大根深 shu shen
树碑立传 shu zhuan
森罗万象 sen xiang
鸟语花香 niao xiang
鸟尽弓藏 niao cang
鸟枪换炮 niao pao
鸟飞兔走 niao zou
鱼米之乡 yu xiang
鱼贯而入 yu ru
鱼目混珠 yu zhu
鱼跃龙门 yu men
鱼水情深 yu shen
鱼龙混杂 yu za
鱼死网破 yu po
鱼沉雁落 yu luo
龙飞凤舞 long wu
龙马精神 long shen
龙腾虎跃 long yue
龙争虎斗 long dou
龙潭虎穴 long xue
龙吟虎啸 long xiao
龙盘虎踞 long ju
虎头蛇尾 hu wei
虎视眈眈 hu dan
虎口拔牙 hu ya
虎背熊腰 hu yao
虎虎生威 hu wei
虎落平阳 hu yang
虎口余生 hu sheng
虎头虎脑 hu nao
虎啸风生 hu sheng
马到成功 ma gong
马不停蹄 ma ti
马首是瞻 ma zhan
马革裹尸 ma shi
马放南山 ma shan
马马虎虎 ma hu
马失前蹄 ma ti
牛气冲天 niu tian
牛刀小试 niu shi
牛郎织女 niu nv
牛头马面 niu mian
牛毛细雨 niu yu
牛高马大 niu da
牛鬼蛇神 niu shen
羊肠小道 yang dao
羊入虎口 yang kou
羊质虎皮 yang pi
兔死狐悲 tu bei
兔起鹘落 tu luo
兔死狗烹 tu peng
鸡飞蛋打 ji da
鸡犬不宁 ji ning
鸡犬升天 ji tian
鸡毛蒜皮 ji pi
鸡飞狗跳 ji tiao
鸡鸣狗盗 ji dao
鸡犬相闻 ji wen
狗急跳墙 gou qiang
狗仗人势 gou shi
狗尾续貂 gou diao
狗血淋头 gou tou
鼠目寸光 shu guang
鼠肚鸡肠 shu chang
蛇蝎心肠 she chang
蛇鼠一窝 she wo
猴年马月 hou yue
鹤立鸡群 he qun
鹤发童颜 he yan
鹰击长空 ying kong
燕语莺声 yan sheng
燕瘦环肥 yan fei
雁过拔毛 yan mao
雁过留声 yan sheng
蜂拥而至 feng zhi
蜂飞蝶舞 feng wu
三心二意 san yi
三言两语 san yu
三顾茅庐 san lu
三思而行 san xing
三头六臂 san bi
三番五次 san ci
三令五申 san shen
三足鼎立 san li
三生有幸 san xing
三阳开泰 san tai
三五成群 san qun
三教九流 san liu
三缄其口 san kou
三位一体 san ti
四面八方 si fang
四通八达 si da
四平八稳 si wen
四海为家 si jia
四分五裂 si lie
四海升平 si ping
四书五经 si jing
四脚朝天 si tian
四面楚歌 si ge
五光十色 wu se
五颜六色 wu se
五彩缤纷 wu fen
五花八门 wu men
五湖四海 wu hai
五谷丰登 wu deng
五体投地 wu di
五雷轰顶 wu ding
五福临门 wu men
五音不全 wu quan
五子登科 wu ke
六神无主 liu zhu
六亲不认 liu ren
六六大顺 liu shun
七上八下 qi xia
七嘴八舌 qi she
七手八脚 qi jiao
七零八落 qi luo
七拼八凑 qi cou
七窍生烟 qi yan
七情六欲 qi yu
八面玲珑 ba long
八仙过海 ba hai
八面威风 ba feng
八拜之交 ba jiao
八斗之才 ba cai
八方来财 ba cai
九牛一毛 jiu mao
九死一生 jiu sheng
九霄云外 jiu wai
九五之尊 jiu zun
九牛二虎 jiu hu
九九归一 jiu yi
十全十美 shi mei
十拿九稳 shi wen
十指连心 shi xin
十面埋伏 shi fu
十万火急 shi ji
十室九空 shi kong
百发百中 bai zhong
百战百胜 bai sheng
百依百顺 bai shun
百折不挠 bai nao
百花齐放 bai fang
百家争鸣 bai ming
百尺竿头 bai tou
百川归海 bai hai
百废俱兴 bai xing
百感交集 bai ji
百炼成钢 bai gang
百思不解 bai jie
百步穿杨 bai yang
百密一疏 bai shu
百无禁忌 bai ji
百年好合 bai he
百鸟朝凤 bai feng
百战不殆 bai dai
千军万马 qian ma
千家万户 qian hu
千山万水 qian shui
千言万语 qian yu
千变万化 qian hua
千差万别 qian bie
千真万确 qian que
千辛万苦 qian ku
千丝万缕 qian lv
千方百计 qian ji
千姿百态 qian tai
千载难逢 qian feng
千锤百炼 qian lian
千钧一发 qian fa
千里鹅毛 qian mao
千头万绪 qian xu
千呼万唤 qian huan
千恩万谢 qian xie
千帆竞发 qian fa
千篇一律 qian lv
千秋万代 qian dai
万紫千红 wan hong
万象更新 wan xin
万水千山 wan shan
万众一心 wan xin
万无一失 wan shi
万古长青 wan qing
万马奔腾 wan teng
万事如意 wan yi
万事大吉 wan ji
万箭穿心 wan xin
万全之策 wan ce
万念俱灰 wan hui
万劫不复 wan fu
万寿无疆 wan jiang
万籁俱寂 wan ji
万古流芳 wan fang
万家灯火 wan huo
万里无云 wan yun
吉星高照 ji zhao
吉祥如意 ji yi
吉人天相 ji xiang
福星高照 fu zhao
福如东海 fu hai
福寿康宁 fu ning
福寿双全 fu quan
寿比南山 shou shan
康庄大道 kang dao
安居乐业 an ye
安然无恙 an yang
安之若素 an su
安步当车 an che
安分守己 an ji
安家落户 an hu
安土重迁 an qian
安富尊荣 an rong
安良除暴 an bao
安贫乐道 an dao
安身立命 an ming
安神定志 an zhi
安常处顺 an shun
安邦定国 an guo
和风细雨 he yu
和蔼可亲 he qin
和颜悦色 he se
和睦相处 he chu
和气生财 he cai
和衷共济 he ji
平步青云 ping yun
平易近人 ping ren
平分秋色 ping se
平铺直叙 ping xu
平起平坐 ping zuo
平心静气 ping qi
平白无故 ping gu
平淡无奇 ping qi
喜出望外 xi wai
喜笑颜开 xi kai
喜气洋洋 xi yang
喜闻乐见 xi jian
喜上眉梢 xi shao
喜新厌旧 xi jiu
喜极而泣 xi qi
喜从天降 xi jiang
喜不自胜 xi sheng
喜形于色 xi se
喜结良缘 xi yuan
乐不思蜀 le shu
乐此不疲 le pi
乐善好施 le shi
乐在其中 le zhong
乐极生悲 le bei
乐不可支 le zhi
乐以忘忧 le you
乐天知命 le ming
欢呼雀跃 huan yue
欢天喜地 huan di
欢聚一堂 huan tang
欢欣鼓舞 huan wu
欢声笑语 huan yu
笑逐颜开 xiao kai
笑口常开 xiao kai
笑里藏刀 xiao dao
笑而不语 xiao yu
笑容可掬 xiao ju
哭笑不得 ku de
哭天喊地 ku di
怒发冲冠 nu guan
怒火中烧 nu shao
怒目而视 nu shi
怒气冲天 nu tian
怒不可遏 nu e
愁眉苦脸 chou lian
愁云惨淡 chou dan
愁眉不展 chou zhan
忧心忡忡 you chong
忧国忧民 you min
忧心如焚 you fen
思前想后 si hou
思如泉涌 si yong
思绪万千 si qian
思贤若渴 si ke
集思广益 ji yi
冥思苦想 ming xiang
胡思乱想 hu xiang
朝思暮想 zhao xiang
想入非非 xiang fei
想方设法 xiang fa
知己知彼 zhi bi
知难而进 zhi jin
知难而退 zhi tui
知足常乐 zhi le
知恩图报 zhi bao
知书达理 zhi li
知人善任 zhi ren
知无不言 zhi yan
知遇之恩 zhi en
知错就改 zhi gai
知根知底 zhi di
知情达理 zhi li
知行合一 zhi yi
知音难觅 zhi mi
行云流水 xing shui
行之有效 xing xiao
行有余力 xing li
行色匆匆 xing cong
行尸走肉 xing rou
行善积德 xing de
行稳致远 xing yuan
行侠仗义 xing yi
走马观花 zou hua
走投无路 zou lu
走南闯北 zou bei
走亲访友 zou you
走街串巷 zou xiang
步履维艰 bu jian
步步高升 bu sheng
步步为营 bu ying
步调一致 bu zhi
步履蹒跚 bu shan
跳梁小丑 tiao chou
飞黄腾达 fei da
飞沙走石 fei shi
飞檐走壁 fei bi
飞禽走兽 fei shou
飞蛾扑火 fei huo
飞龙在天 fei tian
飞短流长 fei chang
飞针走线 fei xian
飞来横祸 fei huo
飞鸿踏雪 fei xue
奔腾不息 ben xi
奔走相告 ben gao
奔流不息 ben xi
腾云驾雾 teng wu
学富五车 xue che
学无止境 xue jing
学以致用 xue yong
学而不厌 xue yan
学海无涯 xue ya
学贯中西 xue xi
学有所成 xue cheng
书香门第 shu di
书声琅琅 shu lang
书山有路 shu lu
笔走龙蛇 bi she
笔耕不辍 bi chuo
笔底生花 bi hua
笔下生花 bi hua
笔扫千军 bi jun
画蛇添足 hua zu
画龙点睛 hua jing
画饼充饥 hua ji
琴瑟和鸣 qin ming
琴棋书画 qin hua
琴瑟之好 qin hao
棋逢对手 qi shou
棋高一着 qi zhao
诗情画意 shi yi
诗中有画 shi hua
词不达意 ci yi
词穷理屈 ci qu
歌舞升平 ge ping
歌声嘹亮 ge liang
歌功颂德 ge de
舞文弄墨 wu mo
文质彬彬 wen bin
文韬武略 wen lve
文思泉涌 wen yong
文采飞扬 wen yang
文武双全 wen quan
文房四宝 wen bao
文不加点 wen dian
文过饰非 wen fei
武艺高强 wu qiang
礼尚往来 li lai
礼贤下士 li shi
义不容辞 yi ci
义无反顾 yi gu
义正辞严 yi yan
义薄云天 yi tian
义结金兰 yi lan
义愤填膺 yi ying
仁至义尽 ren jin
仁义道德 ren de
仁心仁术 ren shu
智勇双全 zhi quan
信以为真 xin zhen
信誓旦旦 xin dan
信口开河 xin he
信手拈来 xin lai
信马由缰 xin jiang
信心百倍 xin bei
诚心诚意 cheng yi
诚惶诚恐 cheng kong
诚实守信 cheng xin
德高望重 de zhong
德才兼备 de bei
德艺双馨 de xin
善解人意 shan yi
善始善终 shan zhong
善有善报 shan bao
善罢甘休 shan xiu
善男信女 shan nv
美不胜收 mei shou
美轮美奂 mei huan
美意延年 mei nian
美中不足 mei zu
真知灼见 zhen jian
真心实意 zhen yi
真情实感 zhen gan
真材实料 zhen liao
真相大白 zhen bai
真凭实据 zhen ju
真才实学 zhen xue
情投意合 qing he
情深似海 qing hai
情真意切 qing qie
情同手足 qing zu
情不自禁 qing jin
情有独钟 qing zhong
情有可原 qing yuan
情理之中 qing zhong
情深义重 qing zhong
情窦初开 qing kai
情意绵绵 qing mian
意气风发 yi fa
意气用事 yi shi
意味深长 yi chang
意想不到 yi dao
意犹未尽 yi jin
意兴阑珊 yi shan
意乱情迷 yi mi
意料之中 yi zhong
理直气壮 li zhuang
理所当然 li ran
理屈词穷 li qiong
道听途说 dao shuo
道貌岸然 dao ran
道不拾遗 dao yi
道路以目 dao mu
路见不平 lu ping
路人皆知 lu zhi
路不拾遗 lu yi
顺风顺水 shun shui
顺理成章 shun zhang
顺其自然 shun ran
顺心如意 shun yi
顺水推舟 shun zhou
顺藤摸瓜 shun gua
逆水行舟 ni zhou
逆流而上 ni shang
逆来顺受 ni shou
逆耳忠言 ni yan
进退两难 jin nan
进退维谷 jin gu
进退自如 jin ru
进退有度 jin du
出人头地 chu di
出类拔萃 chu cui
出神入化 chu hua
出奇制胜 chu sheng
出口成章 chu zhang
出言不逊 chu xun
出尔反尔 chu er
出生入死 chu si
出谋划策 chu ce
出头之日 chu ri
初出茅庐 chu lu
初露锋芒 chu mang
初来乍到 chu dao
入木三分 ru fen
入乡随俗 ru su
入不敷出 ru chu
入情入理 ru li
来日方长 lai chang
来龙去脉 lai mai
来者不拒 lai ju
来去自如 lai ru
来势汹汹 lai xiong
来日可期 lai qi
去粗取精 qu jing
去伪存真 qu zhen
回心转意 hui yi
回味无穷 hui qiong
回头是岸 hui an
回光返照 hui zhao
回天乏术 hui shu
回肠荡气 hui qi
归心似箭 gui jian
归根结底 gui di
开门见山 kai shan
开卷有益 kai yi
开天辟地 kai di
开源节流 kai liu
开怀大笑 kai xiao
开诚布公 kai gong
开宗明义 kai yi
开花结果 kai guo
关怀备至 guan zhi
关门大吉 guan ji
闭月羞花 bi hua
闭门造车 bi che
闭目养神 bi shen
闭关锁国 bi guo
合家欢乐 he le
合作共赢 he ying
合二为一 he yi
合情合理 he li
分秒必争 fen zheng
分道扬镳 fen biao
分崩离析 fen xi
分工合作 fen zuo
分甘共苦 fen ku
分文不取 fen qu
分庭抗礼 fen li
分毫不差 fen cha
分忧解难 fen nan
解囊相助 jie zhu
解甲归田 jie tian
难能可贵 nan gui
难舍难分 nan fen
难言之隐 nan yin
难兄难弟 nan di
难以置信 nan xin
难上加难 nan nan
难以为继 nan ji
易如反掌 yi zhang
易守难攻 yi gong
得心应手 de shou
得意洋洋 de yang
得寸进尺 de chi
得天独厚 de hou
得道多助 de zhu
得过且过 de guo
得不偿失 de shi
得意忘形 de xing
得陇望蜀 de shu
得偿所愿 de yuan
失魂落魄 shi po
失道寡助 shi zhu
失而复得 shi de
失之交臂 shi bi
成竹在胸 cheng xiong
成千上万 cheng wan
成群结队 cheng dui
成王败寇 cheng kou
成双成对 cheng dui
成家立业 cheng ye
成熟稳重 cheng zhong
成败得失 cheng shi
成人之美 cheng mei
败兴而归 bai gui
败军之将 bai jiang
败絮其中 bai zhong
胜券在握 sheng wo
胜友如云 sheng yun
胜利在望 sheng wang
胜任愉快 sheng kuai
功成名就 gong jiu
功高盖主 gong zhu
功败垂成 gong cheng
功德无量 gong liang
功亏一篑 gong kui
功不可没 gong mo
名扬四海 ming hai
名列前茅 ming mao
名不虚传 ming chuan
名正言顺 ming shun
名副其实 ming shi
名垂青史 ming shi
名落孙山 ming shan
名满天下 ming xia
名噪一时 ming shi
名不副实 ming shi
名利双收 ming shou
利国利民 li min
利欲熏心 li xin
利令智昏 li hun
利害得失 li shi
害群之马 hai ma
害人害己 hai ji
荣华富贵 rong gui
荣归故里 rong li
富丽堂皇 fu huang
富贵荣华 fu hua
富可敌国 fu guo
富国强兵 fu bing
富甲一方 fu fang
富足安康 fu kang
贵在坚持 gui chi
贵不可言 gui yan
岁岁平安 sui an
岁寒三友 sui you
年富力强 nian qiang
年年有余 nian yu
年轻力壮 nian zhuang
年深日久 nian jiu
年复一年 nian nian
早出晚归 zao gui
晨钟暮鼓 chen gu
晨光熹微 chen wei
夜以继日 ye ri
夜郎自大 ye da
夜不闭户 ye hu
夜静更深 ye shen
夜深人静 ye jing
夜幕降临 ye lin
夜半三更 ye geng
红红火火 hong huo
红光满面 hong mian
红日东升 hong sheng
红装素裹 hong guo
红旗招展 hong zhan
黄粱一梦 huang meng
黄金时代 huang dai
黄道吉日 huang ri
蓝天白云 lan yun
白手起家 bai jia
白璧无瑕 bai xia
白头偕老 bai lao
白日做梦 bai meng
白雪皑皑 bai ai
白驹过隙 bai xi
白纸黑字 bai zi
白里透红 bai hong
白衣天使 bai shi
白云苍狗 bai gou
白浪滔天 bai tian
青出于蓝 qing lan
青红皂白 qing bai
青山绿水 qing shui
青梅竹马 qing ma
青翠欲滴 qing di
青云直上 qing shang
绿树成荫 lv yin
绿水青山 lv shan
绿草如茵 lv yin
绿意盎然 lv ran
绿肥红瘦 lv shou
黑白分明 hei ming
黑灯瞎火 hei huo
紫气东来 zi lai
银装素裹 yin guo
银光闪闪 yin shan
声东击西 sheng xi
声名远扬 sheng yang
声情并茂 sheng mao
声嘶力竭 sheng jie
声色俱厉 sheng li
声泪俱下 sheng xia
声如洪钟 sheng zhong
声名狼藉 sheng ji
声势浩大 sheng da
音容笑貌 yin mao
余音绕梁 yu liang
色彩斑斓 se lan
色厉内荏 se ren
形形色色 xing se
形单影只 xing zhi
形神兼备 xing bei
形影不离 xing li
形影相随 xing sui
如影随形 ru xing
志同道合 zhi he
志在必得 zhi de
志得意满 zhi man
志存高远 zhi yuan
气壮山河 qi he
气宇轩昂 qi ang
气象万千 qi qian
气势磅礴 qi bo
气贯长虹 qi hong
气定神闲 qi xian
气喘吁吁 qi xu
气急败坏 qi huai
神采飞扬 shen yang
神清气爽 shen shuang
神通广大 shen da
神机妙算 shen suan
神来之笔 shen bi
神气十足 shen zu
神魂颠倒 shen dao
神色自若 shen ruo
精益求精 jing jing
精神抖擞 jing sou
精彩纷呈 jing cheng
精诚团结 jing jie
精明能干 jing gan
精打细算 jing suan
精雕细琢 jing zhuo
精忠报国 jing guo
精疲力尽 jing jin
精美绝伦 jing lun
精兵简政 jing zheng
精力充沛 jing pei
魂牵梦萦 hun ying
魂飞魄散 hun san
魂不守舍 hun she
目不转睛 mu jing
目中无人 mu ren
目瞪口呆 mu dai
目眩神迷 mu mi
目光如炬 mu ju
目不暇接 mu jie
目空一切 mu qie
耳聪目明 er ming
耳濡目染 er ran
耳熟能详 er xiang
耳闻目睹 er du
耳目一新 er xin
口若悬河 kou he
口是心非 kou fei
口蜜腹剑 kou jian
口诛笔伐 kou fa
口出狂言 kou yan
口齿伶俐 kou li
口碑载道 kou dao
口耳相传 kou chuan
口干舌燥 kou zao
舌战群儒 she ru
舌灿莲花 she hua
手忙脚乱 shou luan
手舞足蹈 shou dao
手足无措 shou cuo
手不释卷 shou juan
手到擒来 shou lai
手疾眼快 shou kuai
手无寸铁 shou tie
手眼通天 shou tian
手到病除 shou chu
手留余香 shou xiang
足智多谋 zu mou
足不出户 zu hu
身经百战 shen zhan
身心健康 shen kang
身临其境 shen jing
身强力壮 shen zhuang
身手不凡 shen fan
身先士卒 shen zu
身败名裂 shen lie
身轻如燕 shen yan
身无分文 shen wen
身体力行 shen xing
身价百倍 shen bei
头头是道 tou dao
头破血流 tou liu
头昏眼花 tou hua
头重脚轻 tou qing
头角峥嵘 tou rong
头等大事 tou shi
脑洞大开 nao kai
眼疾手快 yan kuai
眼花缭乱 yan luan
眼光独到 yan dao
眼观六路 yan lu
眉开眼笑 mei xiao
眉飞色舞 mei wu
眉清目秀 mei xiu
眉来眼去 mei qu
眉目传情 mei qing
面红耳赤 mian chi
面不改色 mian se
面面俱到 mian dao
面目全非 mian fei
面面相觑 mian qu
面如土色 mian se
衣锦还乡 yi xiang
衣冠楚楚 yi chu
衣食住行 yi xing
衣食无忧 yi you
食古不化 shi hua
食不果腹 shi fu
食之无味 shi wei
食言而肥 shi fei
玉树临风 yu feng
玉洁冰清 yu qing
玉石俱焚 yu fen
玉宇琼楼 yu lou
玉润珠圆 yu yuan
珠光宝气 zhu qi
珠联璧合 zhu he
珠圆玉润 zhu run
宝刀不老 bao lao
车水马龙 che long
船坚炮利 chuan li
丰衣足食 feng shi
丰功伟绩 feng ji
家喻户晓 jia xiao
家常便饭 jia fan
家徒四壁 jia bi
家破人亡 jia wang
国泰民安 guo an
国富民强 guo qiang
国色天香 guo xiang
国士无双 guo shuang
民富国强 min qiang
民安国泰 min tai
民不聊生 min sheng
民风淳朴 min pu
民心所向 min xiang
太平盛世 tai sheng
世外桃源 shi yuan
世态炎凉 shi liang
世风日下 shi xia
世事无常 shi chang
欣欣向荣 xin rong
繁荣昌盛 fan sheng
繁花似锦 fan jin
繁荣富强 fan qiang
兴旺发达 xing da
兴高采烈 xing cai
兴致勃勃 xing bo
兴风作浪 xing lang
兴师动众 xing zhong
兴利除弊 xing bi
蓬勃发展 peng zhan
蓬荜生辉 peng hui
蓬头垢面 peng mian
蒸蒸日上 zheng shang
生机勃勃 sheng bo
生龙活虎 sheng hu
生财有道 sheng dao
生生不息 sheng xi
生机盎然 sheng ran
死里逃生 si sheng
死心塌地 si di
死灰复燃 si ran
死不瞑目 si mu
死而后已 si yi
先发制人 xian ren
先声夺人 xian ren
先见之明 xian ming
先入为主 xian zhu
先苦后甜 xian tian
先礼后兵 xian bing
后起之秀 hou xiu
后顾之忧 hou you
后来居上 hou shang
后生可畏 hou wei
后发制人 hou ren
后继有人 hou ren
前赴后继 qian ji
前功尽弃 qian qi
前程似锦 qian jin
前因后果 qian guo
前所未有 qian you
前呼后拥 qian yong
前车之鉴 qian jian
前仰后合 qian he
左右逢源 zuo yuan
左顾右盼 zuo pan
左思右想 zuo xiang
左右为难 zuo nan
东张西望 dong wang
东山再起 dong qi
东奔西走 dong zou
东拉西扯 dong che
东西南北 dong bei
南腔北调 nan diao
南辕北辙 nan zhe
南柯一梦 nan meng
南来北往 nan wang
南征北战 nan zhan
上善若水 shang shui
上下一心 shang xin
上天入地 shang di
上行下效 shang xiao
上蹿下跳 shang tiao
下笔成章 xia zhang
下不为例 xia li
下里巴人 xia ren
下马看花 xia hua
中流砥柱 zhong zhu
中庸之道 zhong dao
中规中矩 zhong ju
中饱私囊 zhong nang
中气十足 zhong zu
外圆内方 wai fang
外柔内刚 wai gang
内忧外患 nei huan
内柔外刚 nei gang
内外兼修 nei xiu
多多益善 duo shan
多才多艺 duo yi
多愁善感 duo gan
多此一举 duo ju
多管闲事 duo shi
多姿多彩 duo cai
少见多怪 shao guai
少不更事 shao shi
少言寡语 shao yu
小巧玲珑 xiao long
小心翼翼 xiao yi
小题大做 xiao zuo
小试牛刀 xiao dao
小家碧玉 xiao yu
小鸟依人 xiao ren
小桥流水 xiao shui
小有名气 xiao qi
老当益壮 lao zhuang
老马识途 lao tu
老谋深算 lao suan
老骥伏枥 lao li
老泪纵横 lao heng
老态龙钟 lao zhong
老生常谈 lao tan
新陈代谢 xin xie
旧地重游 jiu you
旧话重提 jiu ti
旧貌新颜 jiu yan
好高骛远 hao yuan
好大喜功 hao gong
好逸恶劳 hao lao
好为人师 hao shi
好事多磨 hao mo
好景不长 hao chang
好学不倦 hao juan
再接再厉 zai li
指日可待 zhi dai
"""


@dataclass(frozen=True)
class IdiomEntry:
    word: str
    first_pinyin: str
    last_pinyin: str

    @property
    def first_char(self) -> str:
        return self.word[0]

    @property
    def last_char(self) -> str:
        return self.word[-1]


@dataclass
class PlayerState:
    peer_id: str
    name: str
    score: int = 0
    hearts: int = DEFAULT_HEARTS
    combo: int = 0
    max_combo: int = 0
    correct_count: int = 0
    alive: bool = True
    left: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.peer_id,
            "name": self.name,
            "score": self.score,
            "hearts": self.hearts,
            "combo": self.combo,
            "max_combo": self.max_combo,
            "correct": self.correct_count,
            "alive": self.alive,
            "left": self.left,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PlayerState | None":
        if not isinstance(data, dict):
            return None
        peer_id = data.get("id")
        if not isinstance(peer_id, str) or not peer_id.strip():
            return None
        name = data.get("name")
        name = name.strip()[:32] if isinstance(name, str) and name.strip() else "小伙伴"

        def _int(key: str, default: int = 0) -> int:
            value = data.get(key, default)
            if isinstance(value, bool):
                return default
            try:
                return max(0, int(value))
            except (TypeError, ValueError):
                return default

        hearts = data.get("hearts", DEFAULT_HEARTS)
        try:
            hearts = max(0, int(hearts)) if not isinstance(hearts, bool) else DEFAULT_HEARTS
        except (TypeError, ValueError):
            hearts = DEFAULT_HEARTS
        return cls(
            peer_id=peer_id.strip(),
            name=name,
            score=_int("score"),
            hearts=hearts,
            combo=_int("combo"),
            max_combo=_int("max_combo"),
            correct_count=_int("correct"),
            alive=bool(data.get("alive", hearts > 0)),
            left=bool(data.get("left", False)),
        )


def _parse_bank() -> tuple[IdiomEntry, ...]:
    entries: list[IdiomEntry] = []
    seen: set[str] = set()
    for raw_line in _RAW_BANK.strip().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 3:
            raise RuntimeError(f"成语词库格式错误：{line}")
        word, first_pinyin, last_pinyin = parts
        if len(word) != IDIOM_LENGTH or not all("\u4e00" <= ch <= "\u9fff" for ch in word):
            raise RuntimeError(f"成语词库需要四字汉字：{line}")
        if not _PINYIN_PATTERN.fullmatch(first_pinyin) or not _PINYIN_PATTERN.fullmatch(last_pinyin):
            raise RuntimeError(f"成语词库拼音格式错误：{line}")
        if word in seen:
            continue
        seen.add(word)
        entries.append(IdiomEntry(word, first_pinyin, last_pinyin))
    return tuple(entries)


IDIOM_BANK: tuple[IdiomEntry, ...] = _parse_bank()
IDIOM_INDEX: dict[str, IdiomEntry] = {entry.word: entry for entry in IDIOM_BANK}


def all_idioms() -> tuple[str, ...]:
    return tuple(entry.word for entry in IDIOM_BANK)


def lookup_idiom(word: str) -> IdiomEntry | None:
    return IDIOM_INDEX.get(word)


def clean_mode(value, default: str = DEFAULT_MODE) -> str:
    return value if isinstance(value, str) and value in MODES else default


def clean_turn_seconds(value, default: int = DEFAULT_TURN_SECONDS) -> int:
    if isinstance(value, bool):
        return default
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return default
    return seconds if seconds in TURN_SECOND_OPTIONS else default


def mode_label(mode: str) -> str:
    return "同字模式" if clean_mode(mode) == MODE_EXACT else "同音模式"


def mode_description(mode: str) -> str:
    if clean_mode(mode) == MODE_EXACT:
        return "首字必须和上一成语末字相同"
    return "首字和上一成语末字读音相同即可"


def normalize_answer(text) -> str:
    if not isinstance(text, str):
        return ""
    return _ANSWER_STRIP.sub("", text).strip()


def valid_room_id(value) -> bool:
    return isinstance(value, str) and bool(_ROOM_PATTERN.fullmatch(value))


def new_room_id() -> str:
    return uuid.uuid4().hex[:10]


def idiom_chains(previous_word: str, next_word: str, mode: str = DEFAULT_MODE) -> bool:
    """判断 next_word 能否接在 previous_word 后面（同音模式允许同音不同字）。"""
    prev = IDIOM_INDEX.get(previous_word)
    nxt = IDIOM_INDEX.get(next_word)
    if prev is None or nxt is None:
        return False
    if nxt.word[0] == prev.word[-1]:
        return True
    if clean_mode(mode) == MODE_EXACT:
        return False
    return nxt.first_pinyin == prev.last_pinyin


def available_idioms(
    current_word: str,
    used: Iterable[str],
    mode: str = DEFAULT_MODE,
    limit: int | None = None,
) -> list[str]:
    used_set = set(used)
    result: list[str] = []
    for entry in IDIOM_BANK:
        if entry.word in used_set or entry.word == current_word:
            continue
        if idiom_chains(current_word, entry.word, mode):
            result.append(entry.word)
            if limit is not None and len(result) >= limit:
                break
    return result


def hint_chars(
    current_word: str,
    used: Iterable[str],
    mode: str = DEFAULT_MODE,
    limit: int = HINT_OPTION_COUNT,
) -> list[str]:
    """给出最多 limit 个可接龙成语的开头字（不同字，不直接给答案）。"""
    used_set = set(used)
    chars: list[str] = []
    for entry in IDIOM_BANK:
        if entry.word in used_set or entry.word == current_word:
            continue
        if idiom_chains(current_word, entry.word, mode):
            ch = entry.word[0]
            if ch not in chars:
                chars.append(ch)
                if len(chars) >= limit:
                    break
    return chars


class IdiomGame:
    """一局成语接龙的状态机：房主本地权威运行，客户端只负责展示和提交。"""

    def __init__(
        self,
        room_id: str,
        host_id: str,
        players: list[PlayerState],
        *,
        mode: str = DEFAULT_MODE,
        turn_seconds: int = DEFAULT_TURN_SECONDS,
        rng: random.Random | None = None,
    ) -> None:
        if not players:
            raise ValueError("至少需要一名玩家")
        self.room_id = room_id
        self.host_id = host_id
        self.mode = clean_mode(mode)
        self.turn_seconds = clean_turn_seconds(turn_seconds)
        self.players = list(players)
        self.turn_index = 0
        self.turn_number = 0
        self.current_idiom = ""
        self.used: set[str] = set()
        self.used_order: list[str] = []
        self.chain: list[dict] = []
        self.status = "playing"
        self.winner_id = ""
        self.end_reason = ""
        self.last_event = ""
        self.pending: dict | None = None
        self._rng = rng or random.Random()

    # ------------------------------------------------------------------ setup
    @classmethod
    def start(
        cls,
        room_id: str,
        host_id: str,
        participants: Iterable[tuple[str, str]],
        *,
        mode: str = DEFAULT_MODE,
        turn_seconds: int = DEFAULT_TURN_SECONDS,
        rng: random.Random | None = None,
        start_idiom: str | None = None,
    ) -> "IdiomGame":
        seen: set[str] = set()
        players: list[PlayerState] = []
        for peer_id, name in participants:
            if not peer_id or peer_id in seen:
                continue
            seen.add(peer_id)
            players.append(PlayerState(peer_id=peer_id, name=(name or "小伙伴")[:32]))
        if not players:
            raise ValueError("至少需要一名玩家")
        game = cls(room_id, host_id, players, mode=mode, turn_seconds=turn_seconds, rng=rng)
        game._choose_start_idiom(start_idiom)
        game.last_event = (
            f"游戏开始！轮到「{game.current_player.name}」接龙，{game._turn_hint_text()}"
        )
        return game

    def _choose_start_idiom(self, start_idiom: str | None = None) -> None:
        chosen = ""
        if isinstance(start_idiom, str) and start_idiom in IDIOM_INDEX:
            if available_idioms(start_idiom, {start_idiom}, self.mode, limit=1):
                chosen = start_idiom
        if not chosen:
            candidates = [
                entry.word
                for entry in IDIOM_BANK
                if available_idioms(entry.word, {entry.word}, self.mode, limit=1)
            ]
            chosen = self._rng.choice(candidates or [IDIOM_BANK[0].word])
        self.current_idiom = chosen
        self._mark_used(chosen)
        self.chain = [{"word": chosen, "peer_id": "", "name": "开局", "gain": 0, "kind": "start"}]

    def _mark_used(self, word: str) -> None:
        if word not in self.used:
            self.used.add(word)
            self.used_order.append(word)

    # ------------------------------------------------------------------ helpers
    @property
    def current_player(self) -> PlayerState:
        return self.players[self.turn_index]

    @property
    def alive_players(self) -> list[PlayerState]:
        return [p for p in self.players if p.alive and not p.left]

    @property
    def alive_count(self) -> int:
        return len(self.alive_players)

    def player(self, peer_id: str) -> PlayerState | None:
        for p in self.players:
            if p.peer_id == peer_id:
                return p
        return None

    def _turn_hint_text(self) -> str:
        entry = IDIOM_INDEX[self.current_idiom]
        if self.mode == MODE_EXACT:
            return f"请用「{entry.last_char}」字开头接龙"
        return f"请用和「{entry.last_char}」（{entry.last_pinyin}）同音的字开头接龙"

    def _next_alive_index(self, from_index: int) -> int:
        total = len(self.players)
        for step in range(1, total + 1):
            idx = (from_index + step) % total
            candidate = self.players[idx]
            if candidate.alive and not candidate.left:
                return idx
        return -1

    def _advance_turn(self) -> bool:
        idx = self._next_alive_index(self.turn_index)
        if idx < 0:
            return False
        self.turn_index = idx
        return True

    def _finish_last_alive(self) -> None:
        self.pending = None
        self.status = "ended"
        self.end_reason = "last_alive"
        alive = self.alive_players
        self.winner_id = alive[0].peer_id if alive else ""
        if self.winner_id:
            winner = self.player(self.winner_id)
            suffix = f"「{winner.name}」坚持到最后，赢得了本局！"
        else:
            suffix = "本局结束"
        self.last_event = f"{self.last_event}；{suffix}" if self.last_event else suffix

    def _finish_by_score(self, reason: str) -> None:
        self.pending = None
        self.status = "ended"
        self.end_reason = reason
        ranked = self._ranked_players()
        self.winner_id = ranked[0].peer_id if ranked else ""
        if self.winner_id:
            winner = self.player(self.winner_id)
            suffix = f"「{winner.name}」获得了本局胜利！"
        else:
            suffix = "本局结束"
        self.last_event = f"{self.last_event}；{suffix}" if self.last_event else suffix

    def _ranked_players(self) -> list[PlayerState]:
        indexed = list(enumerate(self.players))

        def sort_key(item: tuple[int, PlayerState]):
            index, p = item
            return (
                -p.score,
                -p.hearts,
                0 if p.alive and not p.left else 1,
                index,
            )

        return [p for _index, p in sorted(indexed, key=sort_key)]

    def ranking(self) -> list[PlayerState]:
        ranked = self._ranked_players()
        if self.winner_id:
            ranked.sort(key=lambda p: 0 if p.peer_id == self.winner_id else 1)
        return ranked

    # ------------------------------------------------------------------ actions
    def submit(self, peer_id: str, text: str) -> dict:
        """接收当前玩家的答案并交给下一位存活玩家判断，不做词库和接龙关系自动校验。"""
        if self.status != "playing":
            return {
                "ok": False,
                "counted": False,
                "reason": "ended",
                "message": "本局已经结束啦",
                "gain": 0,
                "eliminated": False,
                "ended": True,
                "auto_swap": "",
                "pending": None,
            }
        if self.pending is not None:
            return {
                "ok": False,
                "counted": False,
                "reason": "judging",
                "message": "上一位的答案还在等待判断哦",
                "gain": 0,
                "eliminated": False,
                "ended": False,
                "auto_swap": "",
                "pending": dict(self.pending),
            }
        player = self.current_player
        if player.peer_id != peer_id or not player.alive or player.left:
            return {
                "ok": False,
                "counted": False,
                "reason": "not_your_turn",
                "message": "还没轮到你接龙哦",
                "gain": 0,
                "eliminated": False,
                "ended": False,
                "auto_swap": "",
                "pending": None,
            }
        answer = normalize_answer(text)
        if not answer:
            return {
                "ok": False,
                "counted": False,
                "reason": "empty",
                "message": "请输入一个成语",
                "gain": 0,
                "eliminated": False,
                "ended": False,
                "auto_swap": "",
                "pending": None,
            }
        if len(answer) != IDIOM_LENGTH or not all("\u4e00" <= ch <= "\u9fff" for ch in answer):
            return {
                "ok": False,
                "counted": False,
                "reason": "invalid",
                "message": "请提交四字成语（4 个汉字）",
                "gain": 0,
                "eliminated": False,
                "ended": False,
                "auto_swap": "",
                "pending": None,
            }
        judge_index = self._next_alive_index(self.turn_index)
        if judge_index < 0:
            return {
                "ok": False,
                "counted": False,
                "reason": "no_judge",
                "message": "没有可以判断的下一位玩家",
                "gain": 0,
                "eliminated": False,
                "ended": False,
                "auto_swap": "",
                "pending": None,
            }
        judge = self.players[judge_index]
        self.turn_index = judge_index
        self.turn_number += 1
        self.pending = {
            "word": answer,
            "peer_id": player.peer_id,
            "name": player.name,
            "judge_id": judge.peer_id,
            "judge_name": judge.name,
        }
        message = f"「{player.name}」提交了「{answer}」，请「{judge.name}」判断是否正确"
        self.last_event = message
        return {
            "ok": True,
            "counted": True,
            "reason": "pending",
            "message": message,
            "gain": 0,
            "eliminated": False,
            "ended": False,
            "auto_swap": "",
            "pending": dict(self.pending),
        }

    def judge(self, judge_id: str, correct: bool) -> dict:
        """由下一位存活玩家判断上一条提交是否正确。"""
        if self.status != "playing":
            return {
                "handled": False,
                "ok": False,
                "correct": False,
                "reason": "ended",
                "message": "本局已经结束啦",
                "gain": 0,
                "eliminated": False,
                "ended": True,
            }
        pending = self.pending
        if pending is None:
            return {
                "handled": False,
                "ok": False,
                "correct": False,
                "reason": "no_pending",
                "message": "现在没有待判断的答案",
                "gain": 0,
                "eliminated": False,
                "ended": False,
            }
        if judge_id != pending.get("judge_id"):
            return {
                "handled": False,
                "ok": False,
                "correct": False,
                "reason": "not_judge",
                "message": "还没轮到你判断哦",
                "gain": 0,
                "eliminated": False,
                "ended": False,
            }
        submitter = self.player(pending.get("peer_id", ""))
        judge = self.player(pending.get("judge_id", ""))
        if submitter is None or judge is None or submitter.left or not submitter.alive or judge.left or not judge.alive:
            self.pending = None
            return {
                "handled": False,
                "ok": False,
                "correct": False,
                "reason": "invalid_pending",
                "message": "待判断的玩家已不在房间",
                "gain": 0,
                "eliminated": False,
                "ended": self.status == "ended",
            }
        answer = pending["word"]
        self.pending = None
        if correct:
            base = 1
            bonus = 1 if submitter.combo >= 1 else 0
            gain = base + bonus
            submitter.combo += 1
            submitter.max_combo = max(submitter.max_combo, submitter.combo)
            submitter.correct_count += 1
            submitter.score += gain
            self._mark_used(answer)
            self.chain.append(
                {
                    "word": answer,
                    "peer_id": submitter.peer_id,
                    "name": submitter.name,
                    "gain": gain,
                    "kind": "answer",
                }
            )
            self.current_idiom = answer
            message = f"「{judge.name}」判定「{submitter.name}」的「{answer}」接对了！+{gain} 分"
            if bonus:
                message += "（连击加分）"
            self.last_event = message
            self.turn_number += 1
            return {
                "handled": True,
                "ok": True,
                "correct": True,
                "reason": "ok",
                "message": message,
                "gain": gain,
                "eliminated": False,
                "ended": False,
            }
        submitter.hearts = max(0, submitter.hearts - 1)
        submitter.combo = 0
        eliminated = submitter.hearts <= 0
        if eliminated:
            submitter.alive = False
        message = f"「{judge.name}」判定「{submitter.name}」的「{answer}」接错了，扣 1 心"
        if eliminated:
            message += "，出局了"
        self.last_event = message
        self.turn_number += 1
        ended = False
        if self.alive_count <= 1:
            self._finish_last_alive()
            ended = True
            message = self.last_event
        return {
            "handled": True,
            "ok": False,
            "correct": False,
            "reason": "wrong",
            "message": message,
            "gain": 0,
            "eliminated": eliminated,
            "ended": ended,
        }

    def handle_timeout(self, peer_id: str | None = None) -> dict:
        if self.status != "playing":
            return {"handled": False, "ended": True, "message": "本局已经结束啦"}
        if self.pending is not None:
            pending = dict(self.pending)
            judge_id = pending["judge_id"]
            if peer_id is not None and peer_id != judge_id:
                return {"handled": False, "ended": False, "message": ""}
            result = self.judge(judge_id, True)
            if not result.get("handled"):
                return {"handled": False, "ended": result.get("ended", False), "message": result.get("message", "")}
            message = (
                f"「{pending['judge_name']}」判断超时，默认算「{pending['name']}」的"
                f"「{pending['word']}」接对了！+{result.get('gain', 0)} 分"
            )
            if "连击加分" in result.get("message", ""):
                message += "（连击加分）"
            self.last_event = message
            result["message"] = message
            return result
        player = self.current_player
        if peer_id is not None and peer_id != player.peer_id:
            return {"handled": False, "ended": False, "message": ""}
        player.hearts = max(0, player.hearts - 1)
        player.combo = 0
        eliminated = player.hearts <= 0
        if eliminated:
            player.alive = False
        message = f"「{player.name}」超时未答，扣 1 心"
        if eliminated:
            message += "，出局了"
        self.last_event = message
        self.turn_number += 1
        ended = False
        if self.alive_count <= 1:
            self._finish_last_alive()
            ended = True
            message = self.last_event
        else:
            self._advance_turn()
        return {
            "handled": True,
            "ended": ended,
            "message": message,
            "eliminated": eliminated,
        }

    def player_leave(self, peer_id: str) -> dict:
        if self.status != "playing":
            return {"handled": False, "ended": True, "message": ""}
        player = self.player(peer_id)
        if player is None or player.left:
            return {"handled": False, "ended": False, "message": ""}
        was_current = player is self.current_player
        pending = self.pending
        player.left = True
        player.alive = False
        player.hearts = 0
        player.combo = 0
        if pending is not None:
            if peer_id == pending.get("peer_id"):
                self.pending = None
                self.last_event = f"「{player.name}」退出了房间，提交的答案作废"
                self.turn_number += 1
                if self.alive_count <= 1:
                    self._finish_last_alive()
                    return {"handled": True, "ended": True, "message": self.last_event}
                return {"handled": True, "ended": False, "message": self.last_event}
            if peer_id == pending.get("judge_id"):
                if self.alive_count <= 1:
                    self.pending = None
                    self._finish_last_alive()
                    return {"handled": True, "ended": True, "message": self.last_event}
                new_judge = None
                total = len(self.players)
                for step in range(1, total + 1):
                    idx = (self.turn_index + step) % total
                    candidate = self.players[idx]
                    if (
                        candidate.alive
                        and not candidate.left
                        and candidate.peer_id != pending.get("peer_id")
                    ):
                        self.turn_index = idx
                        new_judge = candidate
                        break
                if new_judge is None:
                    self.pending = None
                    self._finish_last_alive()
                    return {"handled": True, "ended": True, "message": self.last_event}
                self.pending["judge_id"] = new_judge.peer_id
                self.pending["judge_name"] = new_judge.name
                self.last_event = f"「{player.name}」退出了房间，改由「{new_judge.name}」判断"
                self.turn_number += 1
                return {"handled": True, "ended": False, "message": self.last_event}
        self.last_event = f"「{player.name}」退出了房间"
        if was_current:
            self.turn_number += 1
        ended = False
        if self.alive_count <= 1:
            self._finish_last_alive()
            ended = True
        elif was_current:
            self._advance_turn()
        return {
            "handled": True,
            "ended": ended,
            "message": self.last_event,
        }

    def host_end(self) -> dict:
        if self.status != "playing":
            return {"handled": False, "ended": True, "message": "本局已经结束啦"}
        self.last_event = "房主结束了本局，按得分结算"
        self._finish_by_score("host_end")
        return {"handled": True, "ended": True, "message": self.last_event}

    # ------------------------------------------------------------------ serialization
    def to_state_dict(self) -> dict:
        used_list = self.used_order[-MAX_SYNC_USED:]
        return {
            "kind": "state",
            "room": self.room_id,
            "host": self.host_id,
            "mode": self.mode,
            "seconds": self.turn_seconds,
            "turn": self.turn_index,
            "turn_no": self.turn_number,
            "idiom": self.current_idiom,
            "players": [p.to_dict() for p in self.players],
            "used": list(used_list),
            "chain": [dict(entry) for entry in self.chain[-MAX_SYNC_CHAIN:]],
            "status": self.status,
            "winner": self.winner_id,
            "end_reason": self.end_reason,
            "event": self.last_event,
            "pending": dict(self.pending) if self.pending and self.status == "playing" else None,
        }

    @classmethod
    def from_state_dict(cls, data: dict) -> "IdiomGame | None":
        normalized = normalize_state(data)
        if normalized is None:
            return None
        players = [PlayerState.from_dict(item) for item in normalized["players"]]
        players = [p for p in players if p is not None]
        if not players:
            return None
        game = cls(
            normalized["room"],
            normalized["host"],
            players,
            mode=normalized["mode"],
            turn_seconds=normalized["seconds"],
        )
        game.turn_index = normalized["turn"]
        game.turn_number = normalized["turn_no"]
        game.current_idiom = normalized["idiom"]
        game.used_order = list(normalized["used"])
        game.used = set(game.used_order)
        game.chain = [dict(entry) for entry in normalized["chain"]]
        game.status = normalized["status"]
        game.winner_id = normalized["winner"]
        game.end_reason = normalized["end_reason"]
        game.last_event = normalized["event"]
        game.pending = dict(normalized["pending"]) if normalized.get("pending") else None
        return game


# ---------------------------------------------------------------------- wire payloads
def encode_invite(room_id: str, mode: str = DEFAULT_MODE, seconds: int = DEFAULT_TURN_SECONDS) -> str:
    return json.dumps(
        {
            "room": room_id,
            "mode": clean_mode(mode),
            "sec": clean_turn_seconds(seconds),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def parse_invite(text) -> dict | None:
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    room = data.get("room")
    if not valid_room_id(room):
        return None
    return {
        "room": room,
        "mode": clean_mode(data.get("mode")),
        "sec": clean_turn_seconds(data.get("sec")),
    }


def invite_summary(invite: dict) -> str:
    return f"{mode_label(invite.get('mode', DEFAULT_MODE))} · 每回合 {clean_turn_seconds(invite.get('sec'))} 秒"


def encode_sync_state(game: IdiomGame) -> str:
    return json.dumps(game.to_state_dict(), ensure_ascii=False, separators=(",", ":"))


def encode_answer(room_id: str, text: str) -> str:
    answer = normalize_answer(text)[:16]
    return json.dumps(
        {"kind": "answer", "room": room_id, "text": answer},
        ensure_ascii=False,
        separators=(",", ":"),
    )


def encode_judge(room_id: str, correct: bool) -> str:
    return json.dumps(
        {"kind": "judge", "room": room_id, "correct": bool(correct)},
        ensure_ascii=False,
        separators=(",", ":"),
    )


def encode_leave(room_id: str) -> str:
    return json.dumps({"kind": "leave", "room": room_id}, ensure_ascii=False, separators=(",", ":"))


def encode_cancel(room_id: str) -> str:
    return json.dumps({"kind": "cancel", "room": room_id}, ensure_ascii=False, separators=(",", ":"))


def _safe_int(value, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def normalize_state(data) -> dict | None:
    """把来自网络的 state 字典收敛成可信字段；结构不对返回 None。"""
    if not isinstance(data, dict) or data.get("kind") != "state":
        return None
    room = data.get("room")
    if not valid_room_id(room):
        return None
    raw_players = data.get("players")
    if not isinstance(raw_players, list):
        return None
    players: list[dict] = []
    for item in raw_players[:MAX_PLAYERS]:
        player = PlayerState.from_dict(item)
        if player is not None:
            players.append(player.to_dict())
    if not players:
        return None
    status = data.get("status")
    if status not in ("playing", "ended"):
        status = "playing"
    raw_used = data.get("used")
    used: list[str] = []
    if isinstance(raw_used, list):
        for word in raw_used[-MAX_SYNC_USED:]:
            if isinstance(word, str) and len(word) == IDIOM_LENGTH:
                used.append(word)
    raw_chain = data.get("chain")
    chain: list[dict] = []
    if isinstance(raw_chain, list):
        for entry in raw_chain[-MAX_SYNC_CHAIN:]:
            if not isinstance(entry, dict):
                continue
            word = entry.get("word")
            if not isinstance(word, str) or len(word) != IDIOM_LENGTH:
                continue
            chain.append(
                {
                    "word": word,
                    "peer_id": str(entry.get("peer_id", "") or ""),
                    "name": str(entry.get("name", "") or "")[:32],
                    "gain": _safe_int(entry.get("gain", 0)),
                    "kind": str(entry.get("kind", "answer") or "answer")[:12],
                }
            )
    turn = _safe_int(data.get("turn", 0))
    turn = min(turn, len(players) - 1)
    idiom = data.get("idiom")
    idiom = idiom if isinstance(idiom, str) and len(idiom) == IDIOM_LENGTH else ""
    event = str(data.get("event", "") or "")[:240]
    winner = data.get("winner")
    winner = winner if isinstance(winner, str) else ""
    end_reason = data.get("end_reason")
    end_reason = end_reason if isinstance(end_reason, str) else ""
    pending = None
    raw_pending = data.get("pending")
    if status == "playing" and isinstance(raw_pending, dict):
        pending_word = normalize_answer(raw_pending.get("word"))
        pending_peer = raw_pending.get("peer_id")
        pending_judge = raw_pending.get("judge_id")
        player_ids = {item["id"] for item in players}
        if (
            len(pending_word) == IDIOM_LENGTH
            and all("\u4e00" <= ch <= "\u9fff" for ch in pending_word)
            and isinstance(pending_peer, str)
            and isinstance(pending_judge, str)
            and pending_peer in player_ids
            and pending_judge in player_ids
            and pending_peer != pending_judge
        ):
            submitter = next(item for item in players if item["id"] == pending_peer)
            judge = next(item for item in players if item["id"] == pending_judge)
            pending = {
                "word": pending_word,
                "peer_id": pending_peer,
                "name": str(raw_pending.get("name", "") or submitter["name"])[:32],
                "judge_id": pending_judge,
                "judge_name": str(raw_pending.get("judge_name", "") or judge["name"])[:32],
            }
    return {
        "kind": "state",
        "room": room,
        "host": str(data.get("host", "") or ""),
        "mode": clean_mode(data.get("mode")),
        "seconds": clean_turn_seconds(data.get("seconds")),
        "turn": turn,
        "turn_no": _safe_int(data.get("turn_no", 0)),
        "idiom": idiom,
        "players": players,
        "used": used,
        "chain": chain,
        "status": status,
        "winner": winner,
        "end_reason": end_reason,
        "event": event,
        "pending": pending,
    }


def decode_sync_message(text) -> dict | None:
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    kind = data.get("kind")
    if kind == "state":
        return normalize_state(data)
    if kind == "answer":
        room = data.get("room")
        answer = normalize_answer(data.get("text"))
        if not valid_room_id(room) or not answer:
            return None
        return {"kind": "answer", "room": room, "text": answer[:16]}
    if kind == "judge":
        room = data.get("room")
        correct = data.get("correct")
        if not valid_room_id(room) or not isinstance(correct, bool):
            return None
        return {"kind": "judge", "room": room, "correct": correct}
    if kind in ("leave", "cancel"):
        room = data.get("room")
        if not valid_room_id(room):
            return None
        return {"kind": kind, "room": room}
    return None
