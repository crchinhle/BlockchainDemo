import csv, statistics as st, collections, json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter
VN=FuncFormatter(lambda v,p: ('%g' % round(v,6)).replace('.',',').replace('-','−'))
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':7.5,'axes.titlesize':8,'axes.labelsize':7.5,
  'xtick.labelsize':7,'ytick.labelsize':7,'legend.fontsize':6.8,'pdf.fonttype':42,'axes.spines.top':False,'axes.spines.right':False,
  'axes.edgecolor':'#555555','axes.linewidth':0.6,'xtick.color':'#333333','ytick.color':'#333333','grid.color':'#e3e3e3','grid.linewidth':0.5})
BLUE,ORANGE,AQUA='#257de0','#f47230','#00b894'; INK='#191919'; INK2='#666666'
OUT='/home/claude/paper/figs/'
runs=list(csv.DictReader(open('/home/claude/analysis/e03_mech_runs.csv')))
for r in runs:
    for k in r:
        try: r[k]=float(r[k])
        except: pass
CFG={'A':'H1: Hybrid, C = 1 s','B':'H5: Hybrid, C = 5 s','C':'TT: đọc trực tiếp'}
COL={'A':BLUE,'B':ORANGE,'C':AQUA}; MK={'A':'o','B':'s','C':'^'}
# ---------- Fig trade-off
fig,(ax1,ax2)=plt.subplots(1,2,figsize=(7.0,2.5),gridspec_kw={'width_ratios':[1.05,1]})
groups=[(50,'A'),(50,'B'),(50,'C'),(100,'A'),(100,'B'),(100,'C')]
x=[0,1,2,3.6,4.6,5.6]
for xi,(rate,lab) in zip(x,groups):
    rs=[r for r in runs if r['rate']==rate and r['label']==lab]
    sch=rs[0]['scheduled']
    allow=st.median(r['allow']/sch for r in rs)*100; deny=st.median(r['deny']/sch for r in rs)*100
    drop=st.median(r['dropped']/sch for r in rs)*100; other=max(0,100-allow-deny-drop)
    b=0
    for v,c,h in [(allow,BLUE,None),(deny,ORANGE,None),(drop,'#bdbdbd','////')]:
        ax1.bar(xi,v,bottom=b,width=0.72,color=c,edgecolor='white',linewidth=1.0,hatch=h)
        if v>=6: ax1.text(xi,b+v/2,f'{v:.0f}',ha='center',va='center',fontsize=6.3,color='white' if c!='#bdbdbd' else INK)
        b+=v
ax1.set_xticks(x); ax1.set_xticklabels(['H1','H5','TT','H1','H5','TT'])
ax1.text(1,-20,'Tải mục tiêu 50 thao tác/s',ha='center',fontsize=7,color=INK2); ax1.text(4.6,-20,'Tải mục tiêu 100 thao tác/s',ha='center',fontsize=7,color=INK2)
ax1.set_ylim(0,100); ax1.set_ylabel('% thao tác theo lịch')
ax1.legend(handles=[plt.Rectangle((0,0),1,1,color=BLUE),plt.Rectangle((0,0),1,1,color=ORANGE),plt.Rectangle((0,0),1,1,facecolor='#bdbdbd',hatch='////',edgecolor='white')],
  labels=['Được phép','Bị từ chối (token hết hạn)','Bỏ trước khi gửi'],loc='upper center',bbox_to_anchor=(0.5,-0.24),ncol=3,frameon=False,handlelength=1.2,columnspacing=0.8)
ax1.set_title('(a) Phân rã kết quả của lịch tải',loc='left',pad=4)
ax1.yaxis.grid(True); ax1.set_axisbelow(True)
for lab in 'ABC':
    for rate,fill in [(50,True),(100,False)]:
        rs=[r for r in runs if r['rate']==rate and r['label']==lab]
        ax2.scatter([r['age_allow_p95']/1000 for r in rs],[r['goodput'] for r in rs],s=16,marker=MK[lab],
          facecolors=COL[lab] if fill else 'white',edgecolors=COL[lab],linewidths=0.9,zorder=3)
ax2.set_xlabel('P95 tuổi bản chụp quyền khi cho phép (s)'); ax2.set_ylabel('Goodput (thao tác được phép/s)')
ax2.set_xlim(0,5.6); ax2.set_ylim(25,50); ax2.grid(True); ax2.set_axisbelow(True)
h=[Line2D([],[],marker=MK[l],linestyle='',markerfacecolor=COL[l],markeredgecolor=COL[l],markersize=4.5,label=CFG[l]) for l in 'ABC']
h+=[Line2D([],[],marker='o',linestyle='',markerfacecolor='#777777',markeredgecolor='#777777',markersize=4.5,label='tải 50 (đặc)'),
    Line2D([],[],marker='o',linestyle='',markerfacecolor='white',markeredgecolor='#777777',markersize=4.5,label='tải 100 (rỗng)')]
ax2.legend(handles=h,loc='upper center',bbox_to_anchor=(0.5,1.0),frameon=False,ncol=1,handletextpad=0.3,borderaxespad=0.2)
ax2.set_title('(b) Goodput theo độ cũ của dữ liệu quyền',loc='left',pad=4)
ax2.xaxis.set_major_formatter(VN); ax2.yaxis.set_major_formatter(VN); ax1.yaxis.set_major_formatter(VN)
fig.subplots_adjust(left=0.07,right=0.99,bottom=0.33,top=0.91,wspace=0.25)
fig.savefig(OUT+'tradeoff.pdf'); plt.close(fig)

# ---------- Fig paired B-A
fig,axs=plt.subplots(1,2,figsize=(3.5,1.75),sharey=True)
for ax,rate in zip(axs,[50,100]):
    for blk in range(1,13):
        a=[r for r in runs if r['rate']==rate and r['label']=='A' and r['block']==blk][0]
        b=[r for r in runs if r['rate']==rate and r['label']=='B' and r['block']==blk][0]
        o=a['order']; ab=o.index('A')<o.index('B')
        ax.scatter(blk,b['goodput']-a['goodput'],marker='o' if ab else '^',s=14,color=BLUE if ab else ORANGE,zorder=3)
    ax.axhline(0,color=INK2,linewidth=0.6); ax.set_xticks([1,4,8,12]); ax.set_xlabel('Khối thử'); ax.set_title(f'Tải mục tiêu {rate} thao tác/s',fontsize=7.2)
    ax.set_ylim(-1,17); ax.yaxis.grid(True); ax.set_axisbelow(True)
axs[0].set_ylabel('H5 − H1 (thao tác được phép/s)')
axs[1].legend(handles=[Line2D([],[],marker='o',linestyle='',color=BLUE,markersize=4,label='H1 chạy trước H5'),Line2D([],[],marker='^',linestyle='',color=ORANGE,markersize=4,label='H5 chạy trước H1')],loc='lower right',frameon=False,handletextpad=0.2)
fig.subplots_adjust(left=0.15,right=0.99,bottom=0.22,top=0.88,wspace=0.12)
fig.savefig(OUT+'paired.pdf'); plt.close(fig)

# ---------- Fig E02C timeline
base='/home/claude/zipdata/e02c-valid-old-token/analysis/'
coh=list(csv.DictReader(open(base+'per-cohort.csv'))); det={r['run']:r for r in csv.DictReader(open(base+'detection-paths.csv'))}
order=[('50','delivered'),('50','missed'),('100','delivered'),('100','missed')]
lab_ev={'delivered':'nhận SK','missed':'bỏ SK'}
fig,axs=plt.subplots(1,2,figsize=(7.0,2.4),sharey=True)
for ax,cohort,title in zip(axs,['old-token','refresh'],['(a) Thiết bị dùng lại token cũ','(b) Thiết bị xin token mới']):
    y=0; ticks=[]; tl=[]
    for gi,(rate,ev) in enumerate(order):
        rows=sorted([r for r in coh if r['cohort']==cohort and r['rate']==rate and r['event']==ev],key=lambda r:r['run'])
        ys=[]
        for r in rows:
            d=det[r['run']]; app=float(d['first_applied_ms'])/1000
            la=float(r['last_allow_ms'])/1000 if r['last_allow_ms'] else None; fd=float(r['first_deny_ms'])/1000
            ax.plot([app,app],[y-0.38,y+0.38],color=INK2,linewidth=1.0)
            if la is not None:
                ax.plot([la,fd],[y,y],color='#9a9a9a',linewidth=0.8,zorder=2)
                ax.scatter(la,y,s=12,color=BLUE,zorder=3)
            ax.scatter(fd,y,s=16,marker='x',color=ORANGE,linewidths=1.0,zorder=3)
            if cohort=='old-token': ax.scatter(float(r['remaining_ms'])/1000,y,s=12,marker='D',facecolors='white',edgecolors=INK,linewidths=0.7,zorder=3)
            ys.append(y); y+=1
        ticks.append(st.mean(ys)); tl.append(f'{rate}, {lab_ev[ev]}'); y+=0.9
        if gi<3: ax.axhline(y-0.95,color='#dddddd',linewidth=0.5)
    ax.set_yticks(ticks); ax.set_yticklabels(tl); ax.set_xlim(0,11.2); ax.set_xlabel('Giây sau xác nhận thu hồi'); ax.set_title(title,loc='left')
    ax.xaxis.grid(True); ax.set_axisbelow(True)
h=[Line2D([],[],marker='o',linestyle='',color=BLUE,markersize=4,label='Lần cho phép cuối'),Line2D([],[],marker='x',linestyle='',color=ORANGE,markersize=4.5,label='Lần từ chối đầu'),
   Line2D([],[],marker='|',linestyle='',color=INK2,markersize=7,label='Áp dụng phiên bản mới (đầu tiên)'),Line2D([],[],marker='D',linestyle='',markerfacecolor='white',markeredgecolor=INK,markersize=3.8,label='Hạn của token cũ')]
axs[0].invert_yaxis(); axs[0].set_ylabel('Tải, sự kiện (SK)')
fig.legend(handles=h,loc='upper center',ncol=4,frameon=False,bbox_to_anchor=(0.57,1.0))
fig.subplots_adjust(left=0.135,right=0.99,bottom=0.17,top=0.85,wspace=0.06)
fig.savefig(OUT+'e02c_timeline.pdf'); plt.close(fig)

# ---------- Fig phase of polling
pr=list(csv.DictReader(open('/home/claude/rf/tables/revocation-runs.csv')))
fig,ax=plt.subplots(figsize=(3.5,1.95))
offs=[0.5,2,4,7,10]
for cohort,col,mk,dx in [('old_token',BLUE,'o',-0.12),('refresh',ORANGE,'s',0.12)]:
    for o in offs:
        v=[float(r[cohort+'_last_allow_ms'])/1000 for r in pr if float(r['offset_s'])==o and r[cohort+'_last_allow_ms']]
        ax.scatter([o+dx]*len(v),v,s=10,marker=mk,facecolors='none',edgecolors=col,linewidths=0.8,zorder=3)
xs=[0,10]; ax.plot(xs,[10-x for x in xs],color=INK2,linestyle='--',linewidth=0.8)
ax.text(3.1,7.95,'P − φ (P = 10 s)',fontsize=6.6,color=INK2,rotation=-27,ha='center',va='center',rotation_mode='anchor')
ax.annotate('chặn bởi hạn bản chụp\nvà token (12 s)',xy=(9.9,1.8),xytext=(5.9,7.6),fontsize=6.3,color=INK2,arrowprops=dict(arrowstyle='->',color=INK2,lw=0.6))
ax.set_xlabel('Độ lệch φ của thời điểm thu hồi trong chu kỳ đọc định kỳ (s)'); ax.set_ylabel('Lần cho phép cuối (s)')
ax.set_xticks(offs); ax.set_xlim(-0.3,10.6); ax.set_ylim(0,10.5); ax.grid(True); ax.set_axisbelow(True)
ax.legend(handles=[Line2D([],[],marker='o',linestyle='',markerfacecolor='none',markeredgecolor=BLUE,markersize=4,label='Token cũ'),Line2D([],[],marker='s',linestyle='',markerfacecolor='none',markeredgecolor=ORANGE,markersize=4,label='Xin token mới')],loc='lower left',frameon=False)
ax.xaxis.set_major_formatter(VN); ax.yaxis.set_major_formatter(VN)
fig.subplots_adjust(left=0.13,right=0.98,bottom=0.21,top=0.97)
fig.savefig(OUT+'poll_phase.pdf'); plt.close(fig)
print('ok')
