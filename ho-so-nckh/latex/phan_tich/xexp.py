import csv, collections, statistics as st
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter
VN=FuncFormatter(lambda v,p: ('%g' % round(v,6)).replace('.',',').replace('-','−'))
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':7.5,'axes.titlesize':8,'axes.labelsize':7.5,
  'xtick.labelsize':7,'ytick.labelsize':7,'legend.fontsize':6.6,'pdf.fonttype':42,'axes.spines.top':False,'axes.spines.right':False,
  'axes.edgecolor':'#555555','axes.linewidth':0.6,'xtick.color':'#333333','ytick.color':'#333333','grid.color':'#e3e3e3','grid.linewidth':0.5})
BLUE,ORANGE,AQUA,YEL='#257de0','#f47230','#00b894','#f2a600'; INK='#191919'; INK2='#666666'
R6='/home/claude/r6/'
rows=[]  # exp, cond, block, label(H5/TT/PG/PG5/H1), R, p, G
hnlat={r['run']:r for r in csv.DictReader(open('/home/claude/analysis/hn_latency.csv'))}
for r in csv.DictReader(open('/home/claude/analysis/e03_mech_runs.csv')):
    m={'A':'H1','B':'H5','C':'TT'}[r['label']]; l=hnlat[r['run']]
    rows.append(('HN','HN-%s'%r['rate'],r['block'],m,float(l['mean_latency_s']),float(l['deny_per_sent']),float(r['goodput'])))
def add(path,exp,condkey,mp):
    for r in csv.DictReader(open(path)):
        c=r[condkey] if condkey!='rate' else r['rate']
        rows.append((exp,'%s-%s'%(exp,c),r['block'],mp[r['label']],float(r['mean_latency_s']),float(r['deny_per_sent']),float(r['goodput'])))
add(R6+'p1/e04-central-2x2/analysis/per-run.csv','ĐC','rate',{'B':'H5','C':'TT','P':'PG','Q':'PG5'})
add(R6+'p1/e06-rpc-delay/analysis/per-run.csv','RPC','d',{'B':'H5','C':'TT','Q':'PG5'})
add(R6+'p2/e09-workload/analysis/per-run.csv','ĐN','setting',{'A':'H1','B':'H5','C':'TT'})
# Đợt 2 S2/S3 (N=32/128) trùng tải ngoài và đã được E14 (đợt 3) thay thế: không dùng
rows=[x for x in rows if x[1] not in ('ĐN-S2','ĐN-S3')]
for r in csv.DictReader(open('/home/claude/r7/mine/per-run.csv')):
    ph=r['phase']
    if ph in ('e13','e13b') and r['tokenMs']!='800': continue
    if ph=='e12': e,c='ĐC','ĐC2-r'+r['rate']
    elif ph in ('e13','e13b'): e,c='ĐN','E13-r'+r['rate']
    elif ph=='e14': e,c='ĐN','E14-N'+r['N']
    else: e,c='ĐN','E16-L'+r['licenses']
    rows.append((e,c,r['block'],r['label'],float(r['Rbar']),float(r['p']),float(r['goodput'])))
w=csv.writer(open('/home/claude/analysis/xexp_runs.csv','w',newline='')); w.writerow(['exp','cond','block','cfg','R','p','G']); w.writerows(rows)
idx={(e,c,b,m):(R,p,G) for e,c,b,m,R,p,G in rows}
pairs=[]
for (e,c,b,m),(R,p,G) in idx.items():
    if m=='H5' and (e,c,b,'TT') in idx:
        Rt,pt,Gt=idx[(e,c,b,'TT')]; pairs.append((e,c,b,R,G-Gt))
summ=collections.defaultdict(list)
for e,c,b,R,d in pairs: summ[c].append((R,d))
for c,v in sorted(summ.items()): print(c,len(v),'R_H5 med %.3f'%st.median(x[0] for x in v),'diff mean %.2f'%st.mean(x[1] for x in v), 'pos %d/%d'%(sum(x[1]>0 for x in v),len(v)))
fig,(ax1,ax2)=plt.subplots(1,2,figsize=(7.0,2.15))
CF=[('H5','Hybrid, bộ đệm 5 s (H5)',ORANGE,'s'),('PG5','PostgreSQL, bộ đệm 5 s',YEL,'D'),('TT','Hợp đồng, đọc trực tiếp (TT)',AQUA,'^'),('PG','PostgreSQL, không bộ đệm',BLUE,'o')]
for m,lab,col,mk in CF:
    pts=[(R,p) for e,c,b,mm,R,p,G in rows if mm==m]
    ax1.scatter([x[0] for x in pts],[x[1]*100 for x in pts],s=11,marker=mk,facecolors=col,edgecolors='white',linewidths=0.4,label=lab,zorder=3)
ax1.set_xlabel(r'Thời gian phản hồi trung bình $\bar R$ của lượt (s)'); ax1.set_ylabel('Từ chối / đã gửi (%)')
ax1.set_xlim(0.25,3.8); ax1.set_ylim(-3,100); ax1.grid(True); ax1.set_axisbelow(True)
ax1.legend(loc='center right',frameon=False,handletextpad=0.2,borderaxespad=0.1)
ax1.set_title('(a) Tỷ lệ từ chối theo thời gian phản hồi',loc='left',pad=4)
EM=[('HN','HN','o'),('ĐC','ĐC (hai đợt)','s'),('RPC','RPC (độ trễ 0–100 ms)','^'),('ĐN','ĐN (phân bố, $N$, số giấy phép)','D')]
for e,lab,mk in EM:
    pts=[(R,d) for ee,c,b,R,d in pairs if ee==e]
    ax2.scatter([x[0] for x in pts],[x[1] for x in pts],s=12,marker=mk,facecolors='none' if e!='HN' else ORANGE,edgecolors=ORANGE,linewidths=0.8,label=lab,zorder=3)
ax2.axhline(0,color=INK,lw=0.7)
ax2.set_xlabel(r'$\bar R$ của lượt H5 trong khối (s)'); ax2.set_ylabel('Goodput H5 $-$ TT (thao tác/s)')
ax2.set_xlim(0.25,3.8); ax2.grid(True); ax2.set_axisbelow(True)
ax2.legend(loc='upper right',frameon=False,handletextpad=0.2,borderaxespad=0.1)
ax2.set_title('(b) Hiệu ghép cặp H5 $-$ TT trong từng khối',loc='left',pad=4)
for a in (ax1,ax2): a.xaxis.set_major_formatter(VN); a.yaxis.set_major_formatter(VN)
fig.subplots_adjust(left=0.065,right=0.99,bottom=0.2,top=0.89,wspace=0.24)
fig.savefig('/home/claude/paper/figs/crossexp.pdf'); fig.savefig('/home/claude/paper/figs/crossexp.png',dpi=200); plt.close(fig)
