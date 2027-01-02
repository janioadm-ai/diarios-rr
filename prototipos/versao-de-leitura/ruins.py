# quantas edições antigas têm leitura ruim: parte das palavras do texto de hoje que existem no vocabulário, edição por edição
import sqlite3,sys,collections,json; sys.path.insert(0,'/home/claude/diarios-rr/scripts'); import releitura as R; from multiprocessing import Pool
def ano(a):
    c=sqlite3.connect(f'file:/home/claude/rel/novo-{a}.sqlite?mode=ro',uri=True); o=[]
    for i,d,n,pg,ocr in c.execute("select id,data,edicao,paginas,ocr from edicoes order by data").fetchall():
        t=b=0; ruins=0
        for (x,) in c.execute("select c.texto from meta m join conteudo c on c.id=m.id where m.edicao_id=?",(i,)):
            p,q=R.qualidade(x or ""); t+=p; b+=q; ruins+=p>=40 and q<.9*p
        o.append((a,d,n,pg,ocr,t,b,ruins))
    return o
if __name__=="__main__":
    T=[]
    with Pool(2) as p:
        for o in p.imap(ano,range(1998,2008)): T+=o
    json.dump(T,open('/home/claude/leis/ruins.json','w'))
    for a in range(1998,2008):
        v=[x for x in T if x[0]==a and x[5]>200]; f=lambda l: sum(x[6]/x[5]<l for x in v)
        print(a,len(v),"edições | abaixo de 85%:",f(.85),"| 90%:",f(.9),"| 93%:",f(.93),"| 95%:",f(.95),"| páginas ruins (<90%):",sum(x[7] for x in v),"de",sum(x[3] for x in v))
    x=[x for x in T if x[1]=="1999-09-27"][0]; print(x,x[6]/x[5])
