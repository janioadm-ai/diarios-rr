import sys,json,statistics; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']; import releitura as R, baixar_ed as B, pymupdf
D="1999-09-27"
def caixa(ps): return min(w[R.X] for w in ps),min(w[R.Y] for w in ps),max(w[R.X]+w[R.LA] for w in ps),max(w[R.Y]+w[R.AL] for w in ps)
def altura(linhas): return statistics.median([w[R.AL] for ln in linhas for w in ln if len(R.chave(w[R.TXT]))>2] or [90])
def lado(ln,calha,alt):
    """Coluna da linha: E, D ou A (atravessa a página)."""
    if not calha: return "A"
    x0,y0,x1,y1=caixa(ln); m=calha[0]+calha[1]*((y0+y1)/2-alt/2)
    return "E" if x1<m+60 else "D" if x0>m-60 else "A"
def pedacos(linhas,letra=20,maximo=620,medida=None):
    fora,atual=[],[]; ps=[w for l in linhas for w in l]; calha=R._calha(ps,*medida,R._inclinacao(ps,altura(linhas))) if medida else None; onde=[lado(l,calha,medida[1]) if medida else "A" for l in linhas]
    def fecha():
        if atual: fora.append(list(atual)); atual.clear()
    for i,ln in enumerate(linhas):
        if atual:
            todas=[linhas[j] for j in atual]; a=caixa([w for l in todas for w in l]); b=caixa(ln); h=altura(todas+[ln]); dpi=letra/(h/10)*72; u=(min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3]))
            px=(u[2]-u[0])/720*dpi*(u[3]-u[1])/720*dpi/784; cruza=min(a[2],b[2])-max(a[0],b[0]); ult=caixa(linhas[atual[-1]])
            if onde[i]!=onde[atual[-1]] or px>maximo or b[1]<ult[1]-h or cruza<-2*h or b[1]-a[3]>7*h: fecha()
        atual.append(i)
    fecha(); o=[]
    for g in fora:
        todas=[linhas[j] for j in g]; x0,y0,x1,y1=caixa([w for l in todas for w in l]); h=altura(todas); dpi=max(110,min(400,letra/(h/10)*72)); o.append({"r":[round(max(0,x0-h)/10,1),round(max(0,y0-.5*h)/10,1),round((x1+h)/10,1),round((y1+.5*h)/10,1)],"dpi":round(dpi),"g":g})
    return o
def linhas_da(reg): return R.montar(R.combinar(reg["l"]),*reg["m"])
if __name__=="__main__":
    S=[]; doc=pymupdf.open(B.pdf(D)); W,H=420,600; out=pymupdf.open(); fl=out.new_page(width=W*5,height=2*(H+20))
    for l in open('amostra_leituras.jsonl'):
        r=json.loads(l); ln=linhas_da(r); P=pedacos(ln,medida=r['m']); S+=[{"n":f"p{r['p']:02d}","d":D,"p":r["p"],"c":[q["r"]+[q["dpi"],sum(len(ln[j]) for j in q["g"])] for q in P]}]; pg=doc[r["p"]-1]
        print(r["p"],len(ln),"linhas",len(P),"pedaços",[(round((q["r"][2]-q["r"][0])/72*q["dpi"]),round((q["r"][3]-q["r"][1])/72*q["dpi"]),q["dpi"]) for q in P])
        for k,q in enumerate(P): pg.draw_rect(pymupdf.Rect(q["r"]),color=(1,0,0) if k%2 else (0,0,1),width=2); pg.insert_text((q["r"][0]+2,q["r"][1]+14),str(k),fontsize=16,color=(1,0,0))
        i=r["p"]-1; c,lh=i%5,i//5; fl.insert_image(pymupdf.Rect(c*W+3,lh*(H+20)+3,(c+1)*W-3,(lh+1)*(H+20)-2),pixmap=pg.get_pixmap(matrix=pymupdf.Matrix(1.4,1.4)))
    fl.get_pixmap(matrix=pymupdf.Matrix(.95,.95)).save('amostra_ped.png'); json.dump(S,open('/home/claude/prova-novo/prova/amostra.json','w')); print(sum(len(x["c"]) for x in S),"pedaços")
