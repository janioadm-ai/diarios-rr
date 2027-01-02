# novo corte das páginas de tabela (3, 4 e 5): a coluna da esquerda vai até o valor, e a da direita começa na margem dela
import sys,json; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']
import amostra_ped as AP, releitura as R, versao as V, calha2, baixar_ed as B, pymupdf
X,Y,LA,AL,TXT=R.X,R.Y,R.LA,R.AL,R.TXT
def linhas_por_margem(reg,x):
    larg,alt=reg["m"]; ps=R.combinar(reg["l"]); topo=[w for w in ps if w[Y]+w[AL]/2<.063*alt]; corpo=[w for w in ps if w[Y]+w[AL]/2>=.063*alt]
    L=lambda q: R.montar(q,larg,alt,colunas=False) if q else []
    e=L([w for w in corpo if w[X]+w[LA]/2<x]); d=L([w for w in corpo if w[X]+w[LA]/2>=x]); return L(topo),e,d
def pedacos(reg,x):
    t,e,d=linhas_por_margem(reg,x); fora=[]; base=0; todas=[]
    for g in (t,e,d):
        if not g: continue
        for q in AP.pedacos(g,maximo=560): q["g"]=[base+j for j in q["g"]]; fora.append(q)
        base+=len(g); todas+=g
    return todas,fora
PAGS=(3,4,5)
def tudo():
    o={}
    for p in PAGS:
        reg=V.REG[p]; ps=[w for l in AP.linhas_da(reg) for w in l]; x=calha2.margem(ps,*reg["m"])[0]; o[p]=pedacos(reg,x)
    return o
if __name__=="__main__":
    S=[]; doc=pymupdf.open(B.pdf("1999-09-27")); W,H=620,880; fl=pymupdf.open().new_page(width=W*3,height=H)
    for c,(p,(lin,P)) in enumerate(tudo().items()):
        S.append({"n":f"p{p:02d}","d":"1999-09-27","p":p,"c":[q["r"]+[q["dpi"],sum(len(lin[j]) for j in q["g"])] for q in P]}); pg=doc[p-1]
        print(p,len(lin),"linhas",len(P),"pedaços",[(round((q["r"][2]-q["r"][0])/72*q["dpi"]),round((q["r"][3]-q["r"][1])/72*q["dpi"]),q["dpi"],sum(len(lin[j]) for j in q["g"])) for q in P])
        for k,q in enumerate(P): pg.draw_rect(pymupdf.Rect(q["r"]),color=(1,0,0) if k%2 else (0,0,1),width=2); pg.insert_text((q["r"][0]+2,q["r"][1]+14),str(k),fontsize=16,color=(1,0,0))
        fl.insert_image(pymupdf.Rect(c*W+3,3,(c+1)*W-3,H-3),pixmap=pg.get_pixmap(matrix=pymupdf.Matrix(1.5,1.5)))
    fl.get_pixmap(matrix=pymupdf.Matrix(1.05,1.05)).save('/tmp/ped2.png'); json.dump(S,open('/home/claude/prova-novo/prova/amostra2.json','w')); print(sum(len(s["c"]) for s in S),"pedaços")
