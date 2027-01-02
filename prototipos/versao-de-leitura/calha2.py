# onde começa a coluna da direita: a margem esquerda em que mais linhas começam, no meio da página, sem palavra atravessando
import sys,collections,statistics; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']
import amostra_ped as AP, releitura as R, versao as V
X,Y,LA,AL,TXT=R.X,R.Y,R.LA,R.AL,R.TXT
def margem(ps,larg,alt):
    h=statistics.median(w[AL] for w in ps if len(R.chave(w[TXT]))>1); inc=R._inclinacao(ps,h); lin=[sorted(l,key=lambda w:w[X]) for l in R._encadear(ps,h,inc)]; ini=[]
    for l in lin:
        for a,b in zip([None]+l,l):
            if (a is None or b[X]-a[X]-a[LA]>1.1*h) and len(R.chave(b[TXT]))>1 and .36*larg<b[X]<.64*larg: ini.append((b[X]+inc*0,b[Y]))
    if not ini: return None
    melhor=max(range(int(.36*larg),int(.64*larg),10),key=lambda x: sum(abs(a-x)<=.45*h for a,_ in ini)); n=sum(abs(a-melhor)<=.45*h for a,_ in ini); x=min(a for a,_ in ini if abs(a-melhor)<=.45*h)
    corta=sum(w[X]<x-.3*h and w[X]+w[LA]>x+.5*h for w in ps if w[Y]>.07*alt)
    return x-.6*h,n,corta,len(lin),h
if __name__=="__main__":
    for p,r in V.REG.items():
        ps=[w for l in AP.linhas_da(r) for w in l]; print(p,"antes:",[round(v,3) for v in (R._calha(ps,*r["m"],R._inclinacao(ps,AP.altura([ps]))) or [])],"agora:",margem(ps,*r["m"]),r["m"])
